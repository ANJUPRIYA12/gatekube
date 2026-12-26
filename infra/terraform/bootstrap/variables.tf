variable "region" {
  description = "Home region for the state bucket and the deploy role's region lock."
  type        = string
  default     = "ap-south-2"

  validation {
    condition     = contains(["ap-south-2", "ap-south-1"], var.region)
    error_message = "Only ap-south-2 (Hyderabad) or the fallback ap-south-1 (Mumbai) are allowed."
  }
}

variable "owner" {
  description = "Tag value for the owner tag (a short handle, not an email)."
  type        = string
}

variable "github_repository" {
  description = "GitHub repository allowed to assume the deploy role, as owner/name."
  type        = string

  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "Use the form owner/name."
  }
}

variable "github_environment" {
  description = "GitHub Actions environment that must be used by jobs assuming the role (add required reviewers to it)."
  type        = string
  default     = "aws"
}

variable "budget_email" {
  description = "Email address that receives budget alerts. Kept in a git-ignored *.tfvars file."
  type        = string
  sensitive   = true
}

variable "budget_monthly_limit_usd" {
  description = "Monthly cost budget in USD (credits excluded). Project total target is < $30."
  type        = number
  default     = 15

  validation {
    condition     = var.budget_monthly_limit_usd > 0 && var.budget_monthly_limit_usd <= 30
    error_message = "The monthly budget must be between 0 and 30 USD."
  }
}

variable "budget_total_limit_usd" {
  description = "Whole-project budget in USD (credits excluded), tracked from budget_start until the credits end."
  type        = number
  default     = 30

  validation {
    condition     = var.budget_total_limit_usd > 0 && var.budget_total_limit_usd <= 30
    error_message = "The project total must be at most 30 USD (brief: keep total use under $30)."
  }
}

variable "budget_start" {
  description = "First day tracked by the budgets, YYYY-MM-DD (first of a month)."
  type        = string
  default     = "2026-12-01"
}

variable "budget_end" {
  description = "Last day tracked by the project-total budget (the free-plan credits end 2027-06-26)."
  type        = string
  default     = "2027-06-30"
}
