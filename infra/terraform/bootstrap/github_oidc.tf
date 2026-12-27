# GitHub Actions -> AWS without long-lived keys: the workflow gets a short-lived OIDC token,
# and AWS STS exchanges it for this role only when the token says it comes from THIS repository
# running in one of the named GitHub environments.

locals {
  account_id      = data.aws_caller_identity.current.account_id
  allowed_regions = ["ap-south-2", "ap-south-1"]
  # Everything a session creates is named gatekube-s-*; the deploy role itself is NOT in that
  # pattern, so the role cannot edit its own permissions.
  session_prefix = "gatekube-s-"
  # The only managed policies the pinned EKS module (v21.31.0, managed node groups, IPv4, no
  # auto mode) attaches to its cluster and node roles.
  eks_managed_policy_arns = [
    "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy",
    "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy",
    "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy",
    "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly",
  ]
  github_subjects = [
    "repo:${var.github_repository}:environment:${var.github_environment}",
    "repo:${var.github_repository}:environment:${var.github_environment}-cleanup",
  ]
}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = local.github_subjects
    }
  }
}

resource "aws_iam_role" "deploy" {
  name                 = "gatekube-github-deploy"
  description          = "Assumed by GitHub Actions (OIDC) to run 4-hour gatekube EKS sessions"
  assume_role_policy   = data.aws_iam_policy_document.trust.json
  max_session_duration = 18000 # 5 h: covers a 4 h session plus teardown
}

data "aws_iam_policy_document" "deploy" {
  # Compute, network and cluster APIs, only in the two allowed regions.
  statement {
    sid = "RegionLockedInfra"
    actions = [
      "ec2:*",
      "eks:*",
      "autoscaling:Describe*",
      "elasticloadbalancing:Describe*",
      "elasticloadbalancing:DeleteLoadBalancer",
      "elasticloadbalancing:DeleteTargetGroup",
      "ssm:GetParameter",
      "ssm:GetParameters",
    ]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:RequestedRegion"
      values   = local.allowed_regions
    }
  }

  # Brief: exactly m7i-flex.large servers. This blocks any instance this role launches directly.
  # Managed node groups launch through the EKS service-linked role, so for nodes the type is
  # enforced by the cluster stack's variable validation and checked by the nightly leftovers job.
  statement {
    sid       = "OnlyM7iFlexLarge"
    effect    = "Deny"
    actions   = ["ec2:RunInstances"]
    resources = ["arn:aws:ec2:*:*:instance/*"]
    condition {
      test     = "StringNotEqualsIfExists"
      variable = "ec2:InstanceType"
      values   = ["m7i-flex.large"]
    }
  }

  # The boundary on session roles must stay (security review F-01).
  statement {
    sid       = "KeepSessionBoundary"
    effect    = "Deny"
    actions   = ["iam:DeleteRolePermissionsBoundary"]
    resources = ["*"]
  }

  # Brief: no NAT gateway, no automatic growth, nothing that bills while idle.
  statement {
    sid    = "NoNatNoGrowthNoPaidExtras"
    effect = "Deny"
    actions = [
      "ec2:CreateNatGateway",
      "ec2:AllocateAddress",
      "ec2:RequestSpotInstances",
      "ec2:PurchaseReservedInstancesOffering",
      "ec2:PurchaseCapacityBlock",
      "ec2:CreateCapacityReservation",
      "eks:UpdateNodegroupConfig",
      "eks:CreateFargateProfile",
      "autoscaling:CreateAutoScalingGroup",
      "autoscaling:UpdateAutoScalingGroup",
      "autoscaling:PutScalingPolicy",
      "autoscaling:SetDesiredCapacity",
      "elasticloadbalancing:CreateLoadBalancer",
      "savingsplans:*",
      "aws-marketplace:*",
    ]
    resources = ["*"]
  }

  # IAM only for session-owned roles/policies (gatekube-s-*). Security review F-01: the role
  # could create a gatekube-s-* role trusting ANY account and attach AdministratorAccess.
  # Now every session role must carry the permissions boundary below (which allows no IAM or
  # STS at all), only the EKS-managed policies the module uses may be attached, and the
  # boundary can't be removed. Read-only and delete actions stay unconditional.
  statement {
    sid = "SessionIamReadAndDelete"
    actions = [
      "iam:DeleteRole", "iam:GetRole", "iam:TagRole", "iam:UntagRole",
      "iam:GetRolePolicy", "iam:ListAttachedRolePolicies", "iam:ListRolePolicies",
      "iam:ListInstanceProfilesForRole", "iam:DeletePolicy", "iam:GetPolicy",
      "iam:GetPolicyVersion", "iam:ListPolicyVersions", "iam:DeletePolicyVersion",
      "iam:TagPolicy", "iam:UntagPolicy",
    ]
    resources = [
      "arn:aws:iam::${local.account_id}:role/${local.session_prefix}*",
      "arn:aws:iam::${local.account_id}:policy/${local.session_prefix}*",
    ]
  }

  statement {
    sid = "SessionRolesOnlyWithBoundary"
    actions = [
      "iam:CreateRole", "iam:PutRolePermissionsBoundary", "iam:UpdateAssumeRolePolicy",
      "iam:PutRolePolicy", "iam:DeleteRolePolicy",
    ]
    resources = ["arn:aws:iam::${local.account_id}:role/${local.session_prefix}*"]
    condition {
      test     = "StringEquals"
      variable = "iam:PermissionsBoundary"
      values   = [aws_iam_policy.session_boundary.arn]
    }
  }

  statement {
    sid       = "AttachOnlyEksManagedPolicies"
    actions   = ["iam:AttachRolePolicy", "iam:DetachRolePolicy"]
    resources = ["arn:aws:iam::${local.account_id}:role/${local.session_prefix}*"]
    condition {
      test     = "ArnEquals"
      variable = "iam:PolicyARN"
      values   = local.eks_managed_policy_arns
    }
    condition {
      test     = "StringEquals"
      variable = "iam:PermissionsBoundary"
      values   = [aws_iam_policy.session_boundary.arn]
    }
  }

  statement {
    sid       = "PassSessionRolesToEksAndEc2"
    actions   = ["iam:PassRole"]
    resources = ["arn:aws:iam::${local.account_id}:role/${local.session_prefix}*"]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["eks.amazonaws.com", "ec2.amazonaws.com"]
    }
  }

  statement {
    sid       = "ServiceLinkedRolesForEks"
    actions   = ["iam:CreateServiceLinkedRole"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "iam:AWSServiceName"
      values   = ["eks.amazonaws.com", "eks-nodegroup.amazonaws.com", "autoscaling.amazonaws.com"]
    }
  }

  statement {
    sid       = "ReadOnlyIdentity"
    actions   = ["sts:GetCallerIdentity", "iam:GetPolicy", "iam:ListAttachedRolePolicies"]
    resources = ["*"]
  }

  statement {
    sid       = "StateBucketList"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }

  statement {
    sid       = "StateBucketObjects"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.state.arn}/*"]
  }
}

resource "aws_iam_role_policy" "deploy" {
  name   = "gatekube-github-deploy"
  role   = aws_iam_role.deploy.id
  policy = data.aws_iam_policy_document.deploy.json
}
