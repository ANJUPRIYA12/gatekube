# 0044 — GitHub Actions reaches AWS through OIDC and one fenced-in role

**Status:** accepted, 2026-12-26

## Context
Stored AWS access keys in GitHub secrets can leak and never expire.

## Decision
- GitHub OIDC provider + role `gatekube-github-deploy`, assumable only by this repository's
  `aws` and `aws-cleanup` environments (token `sub` match), 5-hour sessions.
- The role: EC2/EKS only in ap-south-2/ap-south-1; IAM only on `gatekube-s-*` roles/policies
  (the role cannot edit itself); explicit denies for NAT gateways, Elastic IPs, other instance
  types, node-group scaling, autoscaling groups, load balancers, Spot, Savings Plans,
  Reserved Instances, Marketplace.
- `aws` environment has a required reviewer (a human click per paid session); `aws-cleanup`
  has none so clean-up never waits.

## Alternatives
- Access keys in secrets: simplest, worst security.
- A fully minimal IAM policy: very long and brittle with a fast-moving EKS module; the region
  lock + name fence + denies give most of the protection.

## Consequences
- Bootstrap must be applied by hand once with admin credentials.
- `ec2:*` and `eks:*` in two regions is broad; the denies and tags carry the cost guarantees.
