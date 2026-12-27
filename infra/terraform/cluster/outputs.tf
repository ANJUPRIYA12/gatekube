output "cluster_name" {
  value = module.eks.cluster_name
}

output "region" {
  value = var.region
}

output "cluster_endpoint" {
  value = module.eks.cluster_endpoint
}

output "kubeconfig_command" {
  description = "Run this to point kubectl at the session cluster."
  value       = "aws eks update-kubeconfig --region ${var.region} --name ${module.eks.cluster_name}"
}

output "session_expires_at" {
  value = var.session_expires_at
}

output "node_group_scaling" {
  description = "Should always read min=max=desired=2."
  value       = "min=${var.node_count} max=${var.node_count} desired=${var.node_count} type=${var.node_instance_type}"
}
