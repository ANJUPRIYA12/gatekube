locals {
  # Created by the bootstrap stack (infra/terraform/bootstrap/session_boundary.tf).
  session_boundary_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/gatekube-session-boundary"
  name                 = "gatekube-s-${var.session_id}"

  tags = {
    project              = "gatekube"
    owner                = var.owner
    session-id           = var.session_id
    "session-expires-at" = var.session_expires_at
    managed-by           = "terraform"
  }
}

data "aws_caller_identity" "current" {}

data "aws_availability_zones" "available" {
  state = "available"
  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

# ---------------------------------------------------------------------------------------------
# VPC: two PUBLIC subnets in two AZs (EKS needs subnets in at least two AZs). No private
# subnets, no NAT gateway (0.056 USD/h each), no Elastic IPs. Nodes get an auto-assigned public
# IPv4 (0.005 USD/h each) and reach the internet through the free internet gateway.
# Security: nodes only accept traffic from the cluster security group (module defaults); the
# app is reached with `kubectl port-forward`, never a public LoadBalancer.
# ---------------------------------------------------------------------------------------------
module "vpc" {
  source = "git::https://github.com/terraform-aws-modules/terraform-aws-vpc.git?ref=de96717ffa9ef9315ea14687055c0d53f85db5c6" # v6.9.0

  name = local.name
  cidr = "10.42.0.0/16"

  azs            = slice(data.aws_availability_zones.available.names, 0, 2)
  public_subnets = ["10.42.0.0/20", "10.42.16.0/20"]

  enable_nat_gateway      = false
  single_nat_gateway      = false
  enable_vpn_gateway      = false
  map_public_ip_on_launch = true
  enable_dns_hostnames    = true
  enable_dns_support      = true

  public_subnet_tags = {
    "kubernetes.io/role/elb" = "1"
  }
}

# ---------------------------------------------------------------------------------------------
# EKS: one managed node group, 2 x m7i-flex.large, min = max = desired = 2. No cluster
# autoscaler, no Karpenter, no Fargate, no HPA (brief: no automatic growth).
# Paid extras switched off: KMS key (1 USD/month), CloudWatch control-plane logs.
# ---------------------------------------------------------------------------------------------
module "eks" {
  source = "git::https://github.com/terraform-aws-modules/terraform-aws-eks.git?ref=f057d60777dce405957db9afe9a22cac1783a365" # v21.31.0

  name               = local.name
  kubernetes_version = var.kubernetes_version

  # Passed explicitly (not only via provider default_tags) so the node launch template copies
  # them onto the EC2 instances, EBS volumes and ENIs it creates: the leftovers check needs them.
  tags = local.tags

  vpc_id                   = module.vpc.vpc_id
  subnet_ids               = module.vpc.public_subnets
  control_plane_subnet_ids = module.vpc.public_subnets

  endpoint_public_access       = true
  endpoint_private_access      = true
  endpoint_public_access_cidrs = var.api_allowed_cidrs

  authentication_mode                      = "API"
  enable_cluster_creator_admin_permissions = true
  access_entries = {
    for i, arn in var.admin_principal_arns : "admin-${i}" => {
      principal_arn = arn
      policy_associations = {
        admin = {
          policy_arn   = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"
          access_scope = { type = "cluster" }
        }
      }
    }
  }

  # Cost switches
  create_kms_key              = false
  encryption_config           = null
  enabled_log_types           = []
  create_cloudwatch_log_group = false
  enable_irsa                 = false
  deletion_protection         = false

  iam_role_name            = "${local.name}-cluster"
  iam_role_use_name_prefix = false
  # Required by the deploy role (security review F-01): session roles carry this boundary.
  iam_role_permissions_boundary = local.session_boundary_arn

  addons = {
    vpc-cni = {
      before_compute = true
    }
    kube-proxy = {}
    coredns    = {}
  }

  eks_managed_node_groups = {
    fixed = {
      name            = "${local.name}-ng"
      use_name_prefix = false
      ami_type        = "AL2023_x86_64_STANDARD"
      instance_types  = [var.node_instance_type]
      capacity_type   = "ON_DEMAND"

      min_size     = var.node_count
      max_size     = var.node_count
      desired_size = var.node_count

      disk_size = var.node_disk_gb

      iam_role_name                 = "${local.name}-node"
      iam_role_use_name_prefix      = false
      iam_role_permissions_boundary = local.session_boundary_arn

      labels = {
        "gatekube/session" = var.session_id
      }
    }
  }
}
