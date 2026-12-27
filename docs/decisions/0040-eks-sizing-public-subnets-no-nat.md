# 0040 — EKS sizing: 2 × m7i-flex.large fixed, public subnets, no NAT gateway

**Status:** accepted, 2026-12-26

## Context
The brief fixes the hardware (2 m7i-flex.large, no NAT gateway, no automatic growth) and the
budget (< $30 in total). Most EKS examples put nodes in private subnets behind a NAT gateway
($0.056/h plus data processing) and use an autoscaling node group.

## Decision
- One VPC, two **public** subnets in two AZs (EKS requires two AZs), internet gateway only.
- Nodes get a public IPv4 ($0.005/h each) and reach GHCR / Docker Hub directly.
- One managed node group: AL2023, `m7i-flex.large`, on-demand, min = max = desired = 2.
- Inbound to nodes: only from the cluster security group (module defaults). The app is never
  exposed with a LoadBalancer; demos use in-cluster traffic and `kubectl port-forward`.
- Paid extras off: EKS module's KMS key, CloudWatch control-plane logs, IRSA.
- Guarded three times: Terraform variable validation, IAM deny rules on the deploy role, a
  workflow check of `kubectl get nodes`.

## Alternatives
- Private subnets + NAT gateway: standard, but +$0.22 per 4 h session and forbidden by the brief.
- Private subnets + VPC endpoints (ECR, S3, STS, EC2...): no NAT, but each interface endpoint is
  billed per hour per AZ — more expensive than NAT for a short session.
- k3s on two EC2 instances: no $0.10/h control-plane fee, but not "EKS"; kept as the fallback
  if the Free plan turns out not to allow EKS (docs/aws.md).

## Consequences
- Nodes have public IPs: security relies on security groups (no inbound from the internet).
- ~$1.34 per full session (docs/aws.md), ≈ 22 sessions in $30.
- 2 × 8 GiB RAM total: the demo runs 5 API pods (512 Mi limit each), Postgres, Kafka,
  Prometheus and Argo Rollouts; there is no room to grow, by design.
