#!/usr/bin/env bash
# shellcheck disable=SC2016  # backticks in --query strings are JMESPath literals, not shell
# Find (and optionally destroy) AWS resources that cost money, in ap-south-2 and ap-south-1.
#
#   scripts/aws-leftovers.sh                       # report only; exit 1 if anything billable exists
#   scripts/aws-leftovers.sh --destroy-expired     # also destroy gatekube sessions whose
#                                                  #   session-expires-at tag is in the past (or missing)
#   scripts/aws-leftovers.sh --session 123456      # report only resources of one session
#   scripts/aws-leftovers.sh --destroy-session 123456   # destroy one session (any expiry)
#
# Only resources tagged project=gatekube are ever deleted. Anything else is reported, never touched.
# Needs: aws CLI v2, jq, credentials (locally: your own profile; in CI: the OIDC deploy role).
# Uses only free describe/list APIs (no Cost Explorer calls, which cost $0.01 each).
set -uo pipefail

REGIONS=(ap-south-2 ap-south-1)
MODE=report
SESSION=""
case "${1:-}" in
  --destroy-expired) MODE=destroy-expired ;;
  --session) SESSION="${2:?session id}" ;;
  --destroy-session) MODE=destroy-session; SESSION="${2:?session id}" ;;
  ""|--report) ;;
  *) echo "unknown option $1" >&2; exit 2 ;;
esac

NOW_EPOCH=$(date -u +%s)
FOUND=0
ACTIVE=" "   # session ids of running, not-yet-expired sessions (their nodes/disks are expected)
log() { printf '%s\n' "$*"; }
flag() { FOUND=$((FOUND + 1)); log "  LEFTOVER: $*"; }

region_state() { # opted-in | opt-in-not-required | not-opted-in | unknown (call failed)
  local st
  st=$(aws ec2 describe-regions --region ap-south-1 --all-regions --region-names "$1" \
        --query 'Regions[0].OptInStatus' --output text 2>/dev/null) || st=""
  echo "${st:-unknown}"
}

expired() { # $1 = RFC 3339 time or empty
  [[ -z "$1" || "$1" == "None" ]] && return 0
  local t; t=$(date -u -d "$1" +%s 2>/dev/null) || return 0
  (( t < NOW_EPOCH ))
}

destroy_session() { # $1 region  $2 session id  $3 cluster name
  local r="$1" sid="$2" c="$3"
  log "  DESTROY session $sid in $r (cluster $c)"
  # 1) Terraform, when its state is reachable (CI sets TF_STATE_BUCKET and runs from the repo root).
  if [[ -n "${TF_STATE_BUCKET:-}" && -d infra/terraform/cluster ]]; then
    ( cd infra/terraform/cluster &&
      terraform init -input=false -reconfigure \
        -backend-config="bucket=$TF_STATE_BUCKET" -backend-config="key=sessions/$sid.tfstate" \
        -backend-config="region=${TF_STATE_REGION:-ap-south-2}" >/dev/null &&
      terraform destroy -auto-approve -input=false -var "region=$r" -var "session_id=$sid" \
        -var "session_expires_at=1970-01-01T00:00:00Z" -var "owner=reaper" ) && return 0
    log "  terraform destroy failed; falling back to direct API deletion"
  fi
  # 2) Direct API deletion, in dependency order.
  for ng in $(aws eks list-nodegroups --region "$r" --cluster-name "$c" --query 'nodegroups[]' --output text 2>/dev/null); do
    aws eks delete-nodegroup --region "$r" --cluster-name "$c" --nodegroup-name "$ng" >/dev/null
    aws eks wait nodegroup-deleted --region "$r" --cluster-name "$c" --nodegroup-name "$ng"
  done
  aws eks delete-cluster --region "$r" --name "$c" >/dev/null 2>&1 && aws eks wait cluster-deleted --region "$r" --name "$c"
  local vpcs
  vpcs=$(aws ec2 describe-vpcs --region "$r" --filters Name=tag:project,Values=gatekube Name=tag:session-id,Values="$sid" \
         --query 'Vpcs[].VpcId' --output text)
  for v in $vpcs; do
    for e in $(aws ec2 describe-network-interfaces --region "$r" --filters Name=vpc-id,Values="$v" Name=status,Values=available --query 'NetworkInterfaces[].NetworkInterfaceId' --output text); do
      aws ec2 delete-network-interface --region "$r" --network-interface-id "$e"; done
    for sg in $(aws ec2 describe-security-groups --region "$r" --filters Name=vpc-id,Values="$v" --query "SecurityGroups[?GroupName!='default'].GroupId" --output text); do
      aws ec2 delete-security-group --region "$r" --group-id "$sg" || true; done
    for s in $(aws ec2 describe-subnets --region "$r" --filters Name=vpc-id,Values="$v" --query 'Subnets[].SubnetId' --output text); do
      aws ec2 delete-subnet --region "$r" --subnet-id "$s" || true; done
    for rt in $(aws ec2 describe-route-tables --region "$r" --filters Name=vpc-id,Values="$v" --query 'RouteTables[?!(Associations[?Main])].RouteTableId' --output text); do
      aws ec2 delete-route-table --region "$r" --route-table-id "$rt" || true; done
    for ig in $(aws ec2 describe-internet-gateways --region "$r" --filters Name=attachment.vpc-id,Values="$v" --query 'InternetGateways[].InternetGatewayId' --output text); do
      aws ec2 detach-internet-gateway --region "$r" --internet-gateway-id "$ig" --vpc-id "$v"
      aws ec2 delete-internet-gateway --region "$r" --internet-gateway-id "$ig"; done
    aws ec2 delete-vpc --region "$r" --vpc-id "$v" || log "  could not delete $v yet"
  done
  for role in gatekube-s-"$sid"-cluster gatekube-s-"$sid"-node; do
    aws iam get-role --role-name "$role" >/dev/null 2>&1 || continue
    for p in $(aws iam list-attached-role-policies --role-name "$role" --query 'AttachedPolicies[].PolicyArn' --output text); do
      aws iam detach-role-policy --role-name "$role" --policy-arn "$p"; done
    for p in $(aws iam list-role-policies --role-name "$role" --query 'PolicyNames[]' --output text); do
      aws iam delete-role-policy --role-name "$role" --policy-name "$p"; done
    aws iam delete-role --role-name "$role" || true
  done
}

# Security review F-09: if AWS can't be reached, every list call returns nothing and the report
# would wrongly say "nothing billable". Check the login first and fail loudly.
if [[ -z "$(aws sts get-caller-identity --query Account --output text 2>/dev/null)" ]]; then
  log "ERROR: cannot call AWS (credentials or network); nothing was checked"
  exit 3
fi

for r in "${REGIONS[@]}"; do
  st=$(region_state "$r")
  case "$st" in
    opted-in|opt-in-not-required) ;;
    not-opted-in) log "== $r: not enabled for this account, skipped"; continue ;;
    *) flag "could not check region $r (state: $st)"; continue ;;
  esac
  log "== $r"

  # EKS clusters (0.10 USD/h each)
  for c in $(aws eks list-clusters --region "$r" --query 'clusters[]' --output text); do
    tags=$(aws eks describe-cluster --region "$r" --name "$c" --query 'cluster.tags' --output json)
    project=$(jq -r '.project // empty' <<<"$tags"); sid=$(jq -r '."session-id" // empty' <<<"$tags")
    exp=$(jq -r '."session-expires-at" // empty' <<<"$tags")
    [[ -n "$SESSION" && "$sid" != "$SESSION" ]] && continue
    if [[ "$project" != "gatekube" ]]; then flag "EKS cluster $c (not gatekube; NOT touched)"; continue; fi
    if [[ "$MODE" == destroy-session ]] || { [[ "$MODE" == destroy-expired ]] && expired "$exp"; }; then
      flag "EKS cluster $c session=$sid expires=$exp -> destroying"; destroy_session "$r" "$sid" "$c"
    elif expired "$exp"; then flag "EKS cluster $c session=$sid EXPIRED at $exp"
    else log "  active session: cluster $c session=$sid expires=$exp"; ACTIVE+="$sid "; fi
  done

  filt=(); [[ -n "$SESSION" ]] && filt=(--filters "Name=tag:session-id,Values=$SESSION")
  # EC2 instances that are not terminated
  while read -r id type st proj sid; do
    [[ -z "$id" ]] && continue
    [[ "$ACTIVE" == *" $sid "* && "$type" == m7i-flex.large ]] && { log "  active session node $id ($sid)"; continue; }
    flag "EC2 $id $type $st project=$proj session=$sid"
  done < <(aws ec2 describe-instances --region "$r" "${filt[@]}" --output text \
      --query 'Reservations[].Instances[?State.Name!=`terminated`].[InstanceId,InstanceType,State.Name,(Tags[?Key==`project`].Value)[0],(Tags[?Key==`session-id`].Value)[0]]')
  # EBS volumes (0.0912 USD/GB-month)
  while read -r id size st sid; do
    [[ -z "$id" ]] && continue
    [[ "$ACTIVE" == *" $sid "* ]] && { log "  active session volume $id ($sid)"; continue; }
    flag "EBS $id ${size}GB $st session=$sid"
  done < <(aws ec2 describe-volumes --region "$r" "${filt[@]}" --output text \
      --query 'Volumes[].[VolumeId,Size,State,(Tags[?Key==`session-id`].Value)[0]]')
  # Elastic IPs
  while read -r l; do [[ -n "$l" ]] && flag "EIP $l"; done < <(aws ec2 describe-addresses --region "$r" "${filt[@]}" \
    --query 'Addresses[].[PublicIp,AllocationId]' --output text)
  # NAT gateways (0.056 USD/h)
  while read -r l; do [[ -n "$l" ]] && flag "NAT $l"; done < <(aws ec2 describe-nat-gateways --region "$r" "${filt[@]}" \
    --query 'NatGateways[?State!=`deleted`].[NatGatewayId,State]' --output text)
  # Load balancers (ALB/NLB and classic)
  if [[ -z "$SESSION" ]]; then
    while read -r l; do [[ -n "$l" ]] && flag "ELBv2 $l"; done < <(aws elbv2 describe-load-balancers --region "$r" \
      --query 'LoadBalancers[].[LoadBalancerName,Type]' --output text 2>/dev/null)
    while read -r l; do [[ -n "$l" ]] && flag "ELB-classic $l"; done < <(aws elb describe-load-balancers --region "$r" \
      --query 'LoadBalancerDescriptions[].LoadBalancerName' --output text 2>/dev/null)
  fi
  # gatekube VPCs (free themselves, but a sign of an incomplete teardown)
  while read -r v sid; do
    [[ -z "$v" ]] && continue
    [[ "$ACTIVE" == *" $sid "* ]] && continue
    flag "VPC $v (gatekube session=$sid)"
  done < <(aws ec2 describe-vpcs --region "$r" --output text \
    --filters Name=tag:project,Values=gatekube ${SESSION:+"Name=tag:session-id,Values=$SESSION"} \
    --query 'Vpcs[].[VpcId,(Tags[?Key==`session-id`].Value)[0]]')
done

if (( FOUND > 0 )); then
  log "RESULT: $FOUND leftover item(s) found (see LEFTOVER lines). Check the AWS console and the billing page."
  exit 1
fi
log "RESULT: nothing billable found in ${REGIONS[*]}"
