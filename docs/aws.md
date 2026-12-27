# AWS (phase 5): EKS sessions with Terraform, canary releases, automatic rollback

> **Nothing in this repository has created any AWS resource yet.** Everything below was written
> and checked offline (terraform validate + terraform test with a mocked AWS provider,
> actionlint, shellcheck). The first real run is yours, by hand, following these steps.

## Rules from the brief (enforced where code can enforce them)

| rule | where it is enforced |
|---|---|
| Free plan with $100 credit until 26 June 2027; **never upgrade to a paid plan** | Nothing here can upgrade a plan (it is a console action on the root user). The deploy role also denies Savings Plans, Reserved Instances, Marketplace, capacity purchases. **Never click "Upgrade plan".** |
| Budget alert **first**, ignoring credits | `infra/terraform/bootstrap/budget.tf` (`include_credit = false`, `include_refund = false`), applied first with `-target`; tested in `bootstrap/tests/` |
| 2 × m7i-flex.large, no automatic growth | `cluster/variables.tf` validations (`node_instance_type == "m7i-flex.large"`, `node_count == 2`), node group min = max = desired = 2; deploy role denies `eks:UpdateNodegroupConfig`, ASG create/update/scaling policies, direct `RunInstances` of other types; workflow checks `kubectl get nodes` = 2 × m7i-flex.large; no HPA / cluster-autoscaler / Karpenter installed |
| No NAT gateway | VPC with public subnets only (`enable_nat_gateway = false`); deploy role denies `ec2:CreateNatGateway` and `ec2:AllocateAddress`; test asserts `natgw_ids == []`; nightly check lists NAT gateways |
| Region ap-south-2, else ap-south-1 | variable validation in both stacks; deploy role only works in those two regions (`aws:RequestedRegion`) |
| Sessions ≤ 4 h, destroyed automatically | `aws-session.yml`: session job `timeout-minutes: 190`, separate `teardown` job with `if: always()` (40 min), every resource tagged `session-expires-at`; hourly reaper in `aws-nightly-leftovers.yml` destroys any session past that time |
| Nightly leftover check | `aws-nightly-leftovers.yml` (02:13 IST) + `scripts/aws-leftovers.sh`: lists EKS, EC2, EBS, EIPs, load balancers, NAT gateways in both regions; fails loudly; deletes only `project=gatekube` resources |
| Total < $30 | Monthly budget $15 + whole-project budget $30, both excluding credits, alerts at 50/80/100 %; cost table below: ~ $1.34 per full 4-hour session → at most ~22 sessions; **plan for ≤ 10** |

## Free-plan findings (checked 2026-12-26/27)

`docs.aws.amazon.com` and `aws.amazon.com` were **blocked from this sandbox**, so the findings
below come from web-search results that quote those pages, not from reading the pages
directly. Treat them as **UNVERIFIED until you read the pages yourself** (links below).

1. **EKS on the Free plan: appears allowed.** A search result for the AWS Account Management page
   "Supported AWS services for Sign up for AWS (new)"
   (<https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html>)
   lists Amazon Elastic Kubernetes Service among the services available on the new free plan; usage
   is paid from the credits. **UNVERIFIED** (page not readable from here). If you find EKS is NOT
   allowed on your plan, do **not** upgrade: the closest compliant alternative is k3s on the same
   2 × m7i-flex.large EC2 instances (no EKS control-plane fee); ask before switching.
2. **m7i-flex.large is one of the Free-plan EC2 instance types** (with t3.micro/small,
   t4g.micro/small, c7i-flex.large) for accounts created after 15 July 2025, and its usage is
   deducted from the credits (third-party summaries of the AWS EC2 free-tier docs). **UNVERIFIED.**
3. **When the credits run out or 6 months pass**, the Free plan ends and the account is closed
   (some sources say suspended); AWS keeps data for 90 days unless you upgrade. Upgrading is what
   the brief forbids — so the real protection is to never let usage approach $100. With the
   $30 project cap this is far away. **UNVERIFIED** in the details.
4. The Free plan excludes services that "could quickly use up the credits", e.g. Marketplace,
   Savings Plans, Reserved Instances (AWS FAQ text quoted by search results). **UNVERIFIED.**
5. **ap-south-2 (Hyderabad) is an opt-in region.** Whether a Free-plan account may enable it was
   not found. If enabling fails, use ap-south-1 (Mumbai) — both are allowed by every variable,
   policy and workflow here.

Read these yourself before step 2: <https://aws.amazon.com/free/>,
<https://aws.amazon.com/free/faqs/>,
<https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html>.

## Prices and cost per session (AWS Price List API, read 2026-12-26)

Source: the public, unauthenticated AWS Price List bulk API at
`https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<service>/current/region_index.json`
and the region files it points to. Publication dates of the files used: AmazonEKS
2026-12-15, AmazonEC2 2026-12-24, AmazonVPC 2026-12-14, AWSELB 2026-12-10, AWSDataTransfer
2026-12-16, AWSBudgets 2026-09-11. Prices are on-demand, USD, identical in both regions
unless noted.

| item | ap-south-2 (Hyderabad) | ap-south-1 (Mumbai) | usage type |
|---|---|---|---|
| EKS cluster, standard support | $0.10 / h | $0.10 / h | `AmazonEKS-Hours:perCluster` |
| EKS extended support (old K8s versions) | — | $0.50 / h (line item) | `AmazonEKS-Hours:extendedSupport` — avoided: the workflow refuses non-standard versions |
| m7i-flex.large, Linux, shared tenancy | $0.10075 / h | $0.10075 / h | `BoxUsage:m7i-flex.large` |
| Public IPv4 address (in use or idle) | $0.005 / h | $0.005 / h | `PublicIPv4:InUseAddress` |
| EBS gp3 storage | $0.0912 / GB-month | $0.0912 / GB-month | `VolumeUsage.gp3` |
| NAT gateway (not used) | $0.056 / h | $0.056 / h | `NatGateway-Hours` |
| Application / Network Load Balancer (not used) | $0.0239 / h + LCU | $0.0239 / h + LCU | `LoadBalancerUsage` |
| Data transfer out to internet | first 100 GB/month free (global), then $0.1093 / GB | same | `DataTransfer-Out-Bytes` |
| Data transfer between AZs | $0.01 / GB each way | same | `DataTransfer-Regional-Bytes` |
| AWS Budgets (no actions) | $0.00 | $0.00 | `BudgetsUsage` |
| Cost Explorer API (not used) | $0.01 / request | | `APIRequest` |

Cost of one full 4-hour session (worst case: everything up for the whole 4 h):

| item | arithmetic | USD |
|---|---|---|
| EKS control plane | 0.10 × 4 h | 0.400 |
| 2 nodes | 2 × 0.10075 × 4 h | 0.806 |
| public IPv4 | 4 addresses (2 nodes + margin) × 0.005 × 4 h | 0.080 |
| EBS | 2 × 30 GB × 0.0912 / 730 h × 4 h | 0.030 |
| cross-AZ traffic | ~1 GB each way (estimate) × 0.01 | 0.020 |
| S3 state, data out, image pulls (inbound is free) | a few MB; within free 100 GB | ~0.00 |
| **total** | | **≈ 1.34** |

- $30 / $1.34 ≈ **22 sessions** maximum. Plan for at most **10** to keep a wide margin.
- Per hour ≈ $0.33, so a forgotten cluster costs ≈ $8 per day — this is why the hourly reaper,
  the nightly check and the budget alerts exist.
- Not in the table because nothing here creates them: NAT gateway (+$0.22/session),
  load balancers, KMS keys ($1/month each, the EKS module's default — switched off),
  CloudWatch control-plane logs (switched off), extended-support EKS versions.
- These are list prices; AWS bills partial hours per second for EC2 and per hour for some
  items. The real cost shows in Billing → Bills a day later; record it in
  `eval/results/aws-sessions.md` after each session.

## Versions (checked 2026-12-26)

| tool | version | how checked |
|---|---|---|
| Terraform | 1.17.3 | releases.hashicorp.com (SHA256SUMS verified) |
| hashicorp/aws provider | 6.75.0 | releases.hashicorp.com; GitHub tags |
| terraform-aws-modules/eks | v21.31.0 (commit f057d60) | `git ls-remote --tags` |
| terraform-aws-modules/vpc | v6.9.0 (commit de96717) | `git ls-remote --tags` |
| EKS Kubernetes | 1.37 | third-party trackers: 1.35–1.37 in standard support, 1.37 standard until ~2027-12-01. **UNVERIFIED** (EKS docs blocked) — the workflow checks `aws eks describe-cluster-versions` and refuses anything not `STANDARD_SUPPORT` |
| Argo Rollouts | v1.11.0, chart argo-rollouts 2.44.2 | GitHub tags |
| Prometheus chart | prometheus 31.3.1 | GitHub tags (prometheus-community/helm-charts) |
| Helm / kubectl | v4.3.3 / v1.37.4 | GitHub tags |
| k6 | 2.4.0 | GitHub tags; `docker run grafana/k6:2.4.0 version` |

registry.terraform.io was blocked here, so the modules are pinned as git sources at exact
commits (same code as the registry releases).

## Step by step (you do this; nothing here has been run against AWS)

### 0. Before you start
- Root user with MFA; create an IAM admin user or IAM Identity Center user for daily work.
- Install AWS CLI v2, Terraform 1.17.x, kubectl, helm. Configure a profile (`aws configure sso`
  or access keys for your admin user) — keys stay on your machine, never in the repo.

### 1. Enable Hyderabad (ap-south-2), or decide on Mumbai
Console → account menu → **Account** → **AWS Regions** → Asia Pacific (Hyderabad) → **Enable**,
or: `aws account enable-region --region-name ap-south-2`. Check:
`aws account get-region-opt-status --region-name ap-south-2` → `ENABLED` (can take minutes).
If the Free plan does not allow it, use `ap-south-1` everywhere below.

### 2. Budget alert FIRST (ignores credits)
```bash
cd infra/terraform/bootstrap
cp example.tfvars bootstrap.tfvars      # fill in; *.tfvars is git-ignored
terraform init
terraform apply -var-file=bootstrap.tfvars \
  -target=aws_budgets_budget.monthly -target=aws_budgets_budget.project_total
```
Confirm the subscription email AWS sends. Console → Billing → Budgets: check both budgets show
"Credits: excluded" and alerts at 50/80/100 %. (The annual project-total budget with an end date
is UNVERIFIED behaviour; if the console shows something odd, keep the monthly one and tell me.)

### 3. Bootstrap the rest (state bucket, GitHub OIDC role)
```bash
terraform apply -var-file=bootstrap.tfvars
terraform output    # state_bucket, deploy_role_arn
```
Keep the local `terraform.tfstate` of this stack safe (it is git-ignored).

### 4. GitHub settings (needs the repository to exist — ask before creating/pushing)
- Repository **variables**: `AWS_DEPLOY_ROLE_ARN`, `TF_STATE_BUCKET`, `TF_STATE_REGION`
  (the bootstrap region), `AWS_OWNER_TAG`.
- **Environments**: `aws` (add yourself as required reviewer: every paid session needs your
  click) and `aws-cleanup` (no reviewer: teardown and the reaper must never wait for a human).
- **Required for both environments** (security review F-03): Settings → Environments → each
  environment → *Deployment branches and tags* → **Selected branches: `main` only**, and protect
  `main` (pull request + review, no direct pushes). Otherwise anyone with push access could
  run a workflow on another branch with `environment: aws-cleanup`, which has no reviewer, and
  get the deploy role. The permissions boundary (F-01) stops that from becoming an account
  takeover, but not from costing money. Planned improvement: a separate cleanup role that can
  only describe and delete.
- Make the GHCR package `gatekube-api` **public** after the first push (public packages are
  free; the cluster then pulls without credentials).

### 5. Run a session
Actions → **aws-session** → Run workflow → region `ap-south-2` (or `ap-south-1`), action `demo`.
Approve the `aws` environment when asked. Takes ~60–90 min. Artifacts: `canary-evidence-<run>`.

### 6. Verify teardown (every time)
- The `teardown` job must be green; its last step re-lists everything for the session.
- Run `scripts/aws-leftovers.sh` locally with your profile: expect
  `RESULT: nothing billable found`.
- Next day: Billing → Bills → check the charges for that day and write them down.

## Open risks
- **Free-plan rules UNVERIFIED** (pages blocked here). Read them before step 2.
- **A failed teardown keeps billing** (~$0.33/h) until the hourly reaper or you remove it. The
  reaper needs the `aws-cleanup` environment and repository variables to exist.
- **Hourly reaper uses GitHub Actions minutes** (~720 min/month). Free for public repositories;
  on a private repository that is a third of the free 2,000 minutes — then switch it to every
  3 hours (`17 */3 * * *`).
- The deploy role can create IAM roles named `gatekube-s-*` with any AWS-managed policy attached;
  it is "least-privilege-ish", not minimal.
- The public EKS API endpoint is open to `0.0.0.0/0` (GitHub runner IPs change); access still
  needs IAM. Narrow `api_allowed_cidrs` if you run sessions from your own machine only.
