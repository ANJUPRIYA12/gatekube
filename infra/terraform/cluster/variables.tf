variable "region" {
  description = "ap-south-2 (Hyderabad, opt-in region) or the fallback ap-south-1 (Mumbai)."
  type        = string
  default     = "ap-south-2"

  validation {
    condition     = contains(["ap-south-2", "ap-south-1"], var.region)
    error_message = "Only ap-south-2 (Hyderabad) or ap-south-1 (Mumbai) are allowed."
  }
}

variable "session_id" {
  description = "Unique id of this session (the workflow passes the GitHub run id). Becomes part of every name."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9]{1,20}$", var.session_id))
    error_message = "session_id must be 1-20 lowercase letters or digits."
  }
}

variable "session_expires_at" {
  description = "UTC time (RFC 3339) after which this session must be destroyed. Written to the session-expires-at tag."
  type        = string

  validation {
    condition     = can(formatdate("YYYY", var.session_expires_at))
    error_message = "session_expires_at must be an RFC 3339 timestamp, e.g. 2027-01-10T14:00:00Z."
  }
}

variable "owner" {
  description = "Owner tag (a short handle, not an email)."
  type        = string
}

variable "kubernetes_version" {
  description = "EKS Kubernetes minor version. Must be in STANDARD support (extended support costs 0.60 USD/h instead of 0.10). The workflow checks this with `aws eks describe-cluster-versions` before apply."
  type        = string
  default     = "1.37"

  validation {
    condition     = can(regex("^1\\.[0-9]{2}$", var.kubernetes_version))
    error_message = "Use a <major>.<minor> version such as 1.37."
  }
}

variable "node_instance_type" {
  description = "Brief: m7i-flex.large only."
  type        = string
  default     = "m7i-flex.large"

  validation {
    condition     = var.node_instance_type == "m7i-flex.large"
    error_message = "The brief allows only m7i-flex.large nodes."
  }
}

variable "node_count" {
  description = "Brief: exactly 2 nodes, fixed (min = max = desired)."
  type        = number
  default     = 2

  validation {
    condition     = var.node_count == 2
    error_message = "The brief requires exactly 2 nodes."
  }
}

variable "node_disk_gb" {
  description = "Root EBS gp3 volume per node, GB."
  type        = number
  default     = 30

  validation {
    condition     = var.node_disk_gb >= 20 && var.node_disk_gb <= 40
    error_message = "Keep node disks between 20 and 40 GB."
  }
}

variable "api_allowed_cidrs" {
  description = "CIDRs allowed to reach the public EKS API endpoint. GitHub-hosted runner IPs change, so the default is open; access still needs IAM auth."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "admin_principal_arns" {
  description = "Extra IAM principals (e.g. your own admin user/role) given cluster-admin, so you can kubectl during a session."
  type        = list(string)
  default     = []
}
