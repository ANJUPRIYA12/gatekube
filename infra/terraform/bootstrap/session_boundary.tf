# Permissions boundary for every role a session creates (gatekube-s-*: the EKS cluster role and
# the node role). A boundary caps what a role can do, whatever policies are attached to it.
# Security review F-01: even if a session role's trust policy were changed to let an outside
# account assume it, that account gets no IAM or STS powers, so it can't create admins or
# escalate. Only what the EKS-managed policies of the cluster and nodes need is allowed, and
# only in the two allowed regions.

data "aws_iam_policy_document" "session_boundary" {
  statement {
    sid = "EksClusterAndNodesInAllowedRegions"
    actions = [
      "ec2:*",
      "elasticloadbalancing:*",
      "autoscaling:Describe*",
      "eks:*",
      "eks-auth:AssumeRoleForPodIdentity",
      "ecr:GetAuthorizationToken", "ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer",
      "ecr:BatchGetImage", "ecr:DescribeRepositories", "ecr:DescribeImages", "ecr:ListImages",
      "kms:DescribeKey", "kms:CreateGrant",
    ]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:RequestedRegion"
      values   = local.allowed_regions
    }
  }

  # AmazonEKSClusterPolicy may create the service-linked roles EKS and ELB need, nothing else.
  statement {
    sid       = "OnlyServiceLinkedRoles"
    actions   = ["iam:CreateServiceLinkedRole"]
    resources = ["*"]
    condition {
      test     = "StringLike"
      variable = "iam:AWSServiceName"
      values   = ["eks.amazonaws.com", "eks-nodegroup.amazonaws.com", "elasticloadbalancing.amazonaws.com"]
    }
  }
}

resource "aws_iam_policy" "session_boundary" {
  name        = "gatekube-session-boundary"
  description = "Permissions boundary for gatekube session roles (no IAM/STS, two regions)"
  policy      = data.aws_iam_policy_document.session_boundary.json
}
