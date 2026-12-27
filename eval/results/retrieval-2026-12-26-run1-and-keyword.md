# Retrieval comparison — 2026-12-26T16:45:51Z

Questions: 50 (ids q001-q050), check status: self-checked. git `8771077a2a`. Corpus commits: v1.38 `0efa660f0f`, v1.37 `d443828423`, v1.36 `48085192be`.
Embedder `BAAI/bge-small-en-v1.5`, reranker `Xenova/ms-marco-MiniLM-L-6-v2`. Machine: x86_64, 4 CPUs, cloud dev container (not the 512 MB target).

| Mode | hit@5 | MRR@5 | p50 ms | p95 ms |
|---|---|---|---|---|
| keyword | 0.02 | 0.01 | 0.5 | 3.8 |
| vector | 0.82 | 0.65 | 17.9 | 26.5 |
| hybrid | 0.80 | 0.64 | 18.0 | 25.3 |
| hybrid_rerank | 0.88 | 0.75 | 706.0 | 1265.5 |

## By version (hit@5)

| Mode | v1.36 | v1.37 | v1.38 |
|---|---|---|---|
| keyword | 0.00 (n=16) | 0.00 (n=17) | 0.06 (n=17) |
| vector | 0.81 (n=16) | 0.82 (n=17) | 0.82 (n=17) |
| hybrid | 0.75 (n=16) | 0.82 (n=17) | 0.82 (n=17) |
| hybrid_rerank | 0.88 (n=16) | 1.00 (n=17) | 0.76 (n=17) |

## By question kind (hit@5)

| Mode | ordinary | version_diff |
|---|---|---|
| keyword | 0.03 (n=40) | 0.00 (n=10) |
| vector | 0.80 (n=40) | 0.90 (n=10) |
| hybrid | 0.78 (n=40) | 0.90 (n=10) |
| hybrid_rerank | 0.88 (n=40) | 0.90 (n=10) |

## Misses (expected section not in top 5)

- **keyword** q001: expected tasks/configure-pod-container/assign-memory-resource.md#exceed-a-container-s-memory-limit; got (nothing)
- **keyword** q002: expected tasks/configure-pod-container/configure-liveness-readiness-startup-probes.md#define-startup-probes; got (nothing)
- **keyword** q003: expected tasks/configure-pod-container/pull-image-private-registry.md#create-a-pod-that-uses-your-secret; got (nothing)
- **keyword** q004: expected tasks/configure-pod-container/security-context.md#set-the-security-context-for-a-pod; got (nothing)
- **keyword** q005: expected tasks/configure-pod-container/static-pod.md#configuration-files; got (nothing)
- **keyword** q006: expected tasks/configure-pod-container/quality-service-pod.md#create-a-pod-that-gets-assigned-a-qos-class-of-guaranteed; got (nothing)
- **keyword** q007: expected concepts/configuration/manage-resources-containers.md#pod-level-resource-specification; got (nothing)
- **keyword** q008: expected tasks/configure-pod-container/resize-pod-resources.md#; got (nothing)
- **keyword** q009: expected tasks/configure-pod-container/configure-pod-configmap.md#mounted-configmaps-are-updated-automatically; got (nothing)
- **keyword** q010: expected tasks/administer-cluster/kubelet-in-userns.md#; got concepts/cluster-administration/system-metrics.md#metric-lifecycle, concepts/overview/kubernetes-api.md#api-changes, concepts/scheduling-eviction/topology-spread-constraints.md#spread-constraint-definition, tasks/extend-kubernetes/custom-resources/custom-resource-definition-versioning.md#version-priority, concepts/cluster-administration/node-shutdown.md#enabling-graceful-node-shutdown
- **keyword** q011: expected concepts/storage/persistent-volumes.md#unused-pvc-tracking; got (nothing)
- **keyword** q012: expected concepts/storage/persistent-volumes.md#access-modes; got (nothing)
- **keyword** q013: expected concepts/storage/projected-volumes.md#clustertrustbundle; got (nothing)
- **keyword** q014: expected tasks/administer-cluster/change-pv-reclaim-policy.md#why-change-reclaim-policy-of-a-persistentvolume, tasks/administer-cluster/change-pv-reclaim-policy.md#changing-the-reclaim-policy-of-a-persistentvolume; got (nothing)
- **keyword** q015: expected concepts/storage/storage-classes.md#default-storageclass; got (nothing)
- **keyword** q016: expected concepts/storage/ephemeral-volumes.md#generic-ephemeral-volumes, concepts/storage/ephemeral-volumes.md#lifecycle-and-persistentvolumeclaim; got (nothing)
- **keyword** q017: expected concepts/configuration/configmap.md#motivation; got (nothing)
- **keyword** q018: expected concepts/configuration/secret.md#; got (nothing)
- **keyword** q019: expected concepts/containers/images.md#image-pull-policy; got (nothing)
- **keyword** q020: expected concepts/containers/container-lifecycle-hooks.md#hook-handler-execution; got (nothing)
- **keyword** q021: expected concepts/architecture/nodes.md#node-controller; got (nothing)
- **keyword** q022: expected concepts/architecture/garbage-collection.md#background-deletion, concepts/architecture/garbage-collection.md#foreground-deletion; got tasks/access-application-cluster/service-access-application-cluster.md#cleaning-up, tasks/access-application-cluster/connecting-frontend-backend.md#cleaning-up, concepts/workloads/controllers/replicaset.md#deployment-recommended, concepts/workloads/controllers/deployment.md#strategy, concepts/workloads/controllers/replicationcontroller.md#replicaset
- **keyword** q023: expected concepts/architecture/control-plane-node-communication.md#api-server-to-kubelet; got (nothing)
- **keyword** q024: expected concepts/cluster-administration/logging.md#log-rotation; got (nothing)
- **keyword** q025: expected concepts/cluster-administration/node-shutdown.md#configuring-graceful-node-shutdown; got (nothing)
- **keyword** q026: expected concepts/overview/working-with-objects/labels.md#set-based-requirement; got concepts/overview/working-with-objects/labels.md#list-and-watch-filtering
- **keyword** q027: expected concepts/overview/working-with-objects/names.md#dns-subdomain-names; got (nothing)
- **keyword** q029: expected concepts/policy/resource-quotas.md#quota-and-cluster-capacity; got (nothing)
- **keyword** q030: expected concepts/containers/cri.md#list-streaming; got (nothing)
- **keyword** q031: expected concepts/security/pod-security-admission.md#pod-security-admission-labels-for-namespaces; got (nothing)
- **keyword** q032: expected concepts/security/rbac-good-practices.md#listing-secrets; got (nothing)
- **keyword** q033: expected concepts/security/service-accounts.md#default-service-accounts; got (nothing)
- **keyword** q034: expected concepts/windows/intro.md#windows-nodes-in-kubernetes; got (nothing)
- **keyword** q035: expected concepts/windows/user-guide.md#ensuring-os-specific-workloads-land-on-the-appropriate-container-host; got (nothing)
- **keyword** q036: expected tasks/administer-cluster/configure-upgrade-etcd.md#built-in-snapshot; got (nothing)
- **keyword** q037: expected tasks/administer-cluster/kubeadm/kubeadm-certs.md#check-certificate-expiration, tasks/administer-cluster/kubeadm/kubeadm-certs.md#automatic-certificate-renewal; got (nothing)
- **keyword** q038: expected tasks/administer-cluster/cpu-management-policies.md#windows-support; got (nothing)
- **keyword** q039: expected concepts/storage/projected-volumes.md#podcertificate; got concepts/storage/volume-populators-and-data-sources.md#cross-namespace-data-sources, concepts/scheduling-eviction/dynamic-resource-allocation.md#device-binding-conditions, tasks/administer-cluster/reserve-compute-resources.md#enabling-qos-and-pod-level-cgroups, concepts/workloads/controllers/statefulset.md#persistentvolumeclaim-retention, concepts/cluster-administration/logging.md#container-log-streams
- **keyword** q040: expected concepts/storage/storage-limits.md#preventing-pod-placement-without-csi-driver; got (nothing)
- **keyword** q041: expected tasks/administer-cluster/safely-drain-node.md#use-kubectl-drain-to-remove-a-node-from-service; got (nothing)
- **keyword** q042: expected tasks/administer-cluster/encrypt-data.md#ensure-all-secrets-are-encrypted; got concepts/overview/working-with-objects/storage-version.md#migrating-to-a-different-storage-version, tasks/administer-cluster/kms-provider.md#developing-a-kms-plugin-grpc-server
- **keyword** q043: expected tasks/administer-cluster/reserve-compute-resources.md#node-allocatable; got (nothing)
- **keyword** q044: expected concepts/configuration/manage-resources-containers.md#memory-backed-emptydir; got (nothing)
- **keyword** q045: expected tasks/tls/managing-tls-in-a-cluster.md#trusting-tls-in-a-cluster; got (nothing)
- **keyword** q046: expected tasks/tls/certificate-rotation.md#overview, tasks/tls/certificate-rotation.md#enabling-client-certificate-rotation; got (nothing)
- **keyword** q047: expected tasks/tools/install-kubectl-linux.md#before-you-begin; got (nothing)
- **keyword** q048: expected setup/production-environment/container-runtimes.md#systemd-cgroup-driver, setup/production-environment/container-runtimes.md#cgroup-drivers; got (nothing)
- **keyword** q049: expected setup/production-environment/tools/kubeadm/install-kubeadm.md#swap-configuration; got (nothing)
- **keyword** q050: expected setup/best-practices/cluster-large.md#; got (nothing)
- **vector** q004: expected tasks/configure-pod-container/security-context.md#set-the-security-context-for-a-pod; got tasks/configure-pod-container/image-volumes.md#before-you-begin, tasks/configure-pod-container/image-volumes.md#further-reading, tasks/configure-pod-container/create-hostprocess-pod.md#containerd-v1-7-and-greater, tasks/inject-data-application/downward-api-volume-expose-pod-information.md#store-pod-fields, tasks/configure-pod-container/configure-volume-storage.md#configure-a-volume-for-a-pod
- **vector** q007: expected concepts/configuration/manage-resources-containers.md#pod-level-resource-specification; got tasks/configure-pod-container/resize-exclusive-cpus.md#what-s-next, tasks/administer-cluster/manage-resources/cpu-default-namespace.md#for-app-developers, tasks/configure-pod-container/quality-service-pod.md#for-app-developers, tasks/administer-cluster/manage-resources/quota-memory-cpu-namespace.md#for-app-developers, tasks/administer-cluster/manage-resources/memory-default-namespace.md#for-app-developers
- **vector** q021: expected concepts/architecture/nodes.md#node-controller; got concepts/workloads/pods/disruptions.md#pod-disruption-conditions, tasks/run-application/run-replicated-stateful-application.md#drain-a-node, concepts/cluster-administration/node-shutdown.md#configuring-graceful-node-shutdown, concepts/workloads/pods/pod-lifecycle.md#detection-of-kubelet-restarts, concepts/services-networking/network-policies.md#pod-lifecycle
- **vector** q022: expected concepts/architecture/garbage-collection.md#background-deletion, concepts/architecture/garbage-collection.md#foreground-deletion; got concepts/workloads/controllers/replicaset.md#deployment-recommended, concepts/workloads/controllers/deployment.md#, concepts/workloads/controllers/deployment.md#use-case, concepts/workloads/controllers/replicaset.md#isolating-pods-from-a-replicaset, concepts/workloads/controllers/replicaset.md#deleting-a-replicaset-and-its-pods
- **vector** q027: expected concepts/overview/working-with-objects/names.md#dns-subdomain-names; got concepts/overview/working-with-objects/names.md#names, concepts/overview/working-with-objects/names.md#, concepts/overview/working-with-objects/names.md#rfc-1035-label-names, tasks/extend-kubernetes/custom-resources/custom-resource-definitions.md#validation-rules, tasks/administer-cluster/quota-api-object.md#clean-up
- **vector** q031: expected concepts/security/pod-security-admission.md#pod-security-admission-labels-for-namespaces; got tasks/configure-pod-container/enforce-standards-namespace-labels.md#, setup/best-practices/enforcing-pod-security-standards.md#configure-all-cluster-namespaces, tasks/configure-pod-container/enforce-standards-namespace-labels.md#applying-to-all-namespaces, tasks/configure-pod-container/migrate-from-psp.md#review-namespace-permissions, tasks/configure-pod-container/enforce-standards-namespace-labels.md#requiring-the-baseline-pod-security-standard-with-namespace-labels
- **vector** q033: expected concepts/security/service-accounts.md#default-service-accounts; got tasks/configure-pod-container/configure-service-account.md#use-the-default-service-account-to-access-the-api-server, concepts/security/service-accounts.md#assign-to-pod, concepts/security/application-security-checklist.md#service-account, tasks/configure-pod-container/configure-service-account.md#, tasks/configure-pod-container/configure-service-account.md#use-multiple-service-accounts
- **vector** q034: expected concepts/windows/intro.md#windows-nodes-in-kubernetes; got setup/production-environment/_index.md#production-control-plane, concepts/windows/_index.md#, concepts/architecture/_index.md#, concepts/cluster-administration/compatibility-version.md#, setup/_index.md#what-s-next
- **vector** q041: expected tasks/administer-cluster/safely-drain-node.md#use-kubectl-drain-to-remove-a-node-from-service; got concepts/workloads/pods/disruptions.md#pdb-example, tasks/administer-cluster/safely-drain-node.md#, tasks/administer-cluster/safely-drain-node.md#configure-poddisruptionbudget, concepts/security/linux-kernel-security-constraints.md#what-s-next, tasks/configure-pod-container/migrate-from-psp.md#eliminate-non-standard-options
- **hybrid** q004: expected tasks/configure-pod-container/security-context.md#set-the-security-context-for-a-pod; got tasks/configure-pod-container/image-volumes.md#before-you-begin, tasks/configure-pod-container/image-volumes.md#further-reading, tasks/configure-pod-container/create-hostprocess-pod.md#containerd-v1-7-and-greater, tasks/inject-data-application/downward-api-volume-expose-pod-information.md#store-pod-fields, tasks/configure-pod-container/configure-volume-storage.md#configure-a-volume-for-a-pod
- **hybrid** q007: expected concepts/configuration/manage-resources-containers.md#pod-level-resource-specification; got tasks/configure-pod-container/resize-exclusive-cpus.md#what-s-next, tasks/administer-cluster/manage-resources/cpu-default-namespace.md#for-app-developers, tasks/configure-pod-container/quality-service-pod.md#for-app-developers, tasks/administer-cluster/manage-resources/quota-memory-cpu-namespace.md#for-app-developers, tasks/administer-cluster/manage-resources/memory-default-namespace.md#for-app-developers
- **hybrid** q021: expected concepts/architecture/nodes.md#node-controller; got concepts/workloads/pods/disruptions.md#pod-disruption-conditions, tasks/run-application/run-replicated-stateful-application.md#drain-a-node, concepts/cluster-administration/node-shutdown.md#configuring-graceful-node-shutdown, concepts/workloads/pods/pod-lifecycle.md#detection-of-kubelet-restarts, concepts/services-networking/network-policies.md#pod-lifecycle
- **hybrid** q022: expected concepts/architecture/garbage-collection.md#background-deletion, concepts/architecture/garbage-collection.md#foreground-deletion; got concepts/workloads/controllers/replicaset.md#deployment-recommended, concepts/workloads/controllers/deployment.md#strategy, concepts/workloads/controllers/replicaset.md#deleting-just-a-replicaset, concepts/workloads/controllers/deployment.md#label-selector-updates, tasks/access-application-cluster/service-access-application-cluster.md#cleaning-up
- **hybrid** q027: expected concepts/overview/working-with-objects/names.md#dns-subdomain-names; got concepts/overview/working-with-objects/names.md#names, concepts/overview/working-with-objects/names.md#, concepts/overview/working-with-objects/names.md#rfc-1035-label-names, tasks/extend-kubernetes/custom-resources/custom-resource-definitions.md#validation-rules, tasks/administer-cluster/quota-api-object.md#clean-up
- **hybrid** q031: expected concepts/security/pod-security-admission.md#pod-security-admission-labels-for-namespaces; got tasks/configure-pod-container/enforce-standards-namespace-labels.md#, setup/best-practices/enforcing-pod-security-standards.md#configure-all-cluster-namespaces, tasks/configure-pod-container/enforce-standards-namespace-labels.md#applying-to-all-namespaces, tasks/configure-pod-container/migrate-from-psp.md#review-namespace-permissions, tasks/configure-pod-container/enforce-standards-namespace-labels.md#requiring-the-baseline-pod-security-standard-with-namespace-labels
- **hybrid** q033: expected concepts/security/service-accounts.md#default-service-accounts; got tasks/configure-pod-container/configure-service-account.md#use-the-default-service-account-to-access-the-api-server, concepts/security/service-accounts.md#assign-to-pod, concepts/security/application-security-checklist.md#service-account, tasks/configure-pod-container/configure-service-account.md#, tasks/configure-pod-container/configure-service-account.md#use-multiple-service-accounts
- **hybrid** q034: expected concepts/windows/intro.md#windows-nodes-in-kubernetes; got setup/production-environment/_index.md#production-control-plane, concepts/windows/_index.md#, concepts/architecture/_index.md#, concepts/cluster-administration/compatibility-version.md#, setup/_index.md#what-s-next
- **hybrid** q041: expected tasks/administer-cluster/safely-drain-node.md#use-kubectl-drain-to-remove-a-node-from-service; got concepts/workloads/pods/disruptions.md#pdb-example, tasks/administer-cluster/safely-drain-node.md#, tasks/administer-cluster/safely-drain-node.md#configure-poddisruptionbudget, concepts/security/linux-kernel-security-constraints.md#what-s-next, tasks/configure-pod-container/migrate-from-psp.md#eliminate-non-standard-options
- **hybrid** q042: expected tasks/administer-cluster/encrypt-data.md#ensure-all-secrets-are-encrypted; got concepts/overview/working-with-objects/storage-version.md#migrating-to-a-different-storage-version, tasks/administer-cluster/decrypt-data.md#what-s-next, tasks/administer-cluster/kms-provider.md#developing-a-kms-plugin-grpc-server, tasks/administer-cluster/encrypt-data.md#what-s-next, tasks/administer-cluster/decrypt-data.md#decrypting-all-data
- **hybrid_rerank** q007: expected concepts/configuration/manage-resources-containers.md#pod-level-resource-specification; got concepts/configuration/manage-resources-containers.md#example-1, tasks/configure-pod-container/assign-pod-level-resources.md#create-a-pod-with-resource-requests-and-limits-at-both-pod-level-and-container-level, tasks/configure-pod-container/assign-pod-level-resources.md#create-a-pod-with-cpu-requests-and-limits-at-pod-level, tasks/configure-pod-container/assign-pod-level-resources.md#for-application-developers, tasks/configure-pod-container/resize-container-resources.md#for-application-developers
- **hybrid_rerank** q018: expected concepts/configuration/secret.md#; got concepts/security/secrets-good-practices.md#configure-encryption-at-rest, concepts/security/secrets-good-practices.md#avoid-sharing-secret-manifests, tasks/administer-cluster/encrypt-data.md#determining-whether-encryption-at-rest-is-already-enabled, tasks/administer-cluster/decrypt-data.md#determine-whether-encryption-at-rest-is-already-enabled, tasks/administer-cluster/encrypt-data.md#verifying-that-data-is-encrypted
- **hybrid_rerank** q021: expected concepts/architecture/nodes.md#node-controller; got concepts/workloads/pods/pod-lifecycle.md#detection-of-kubelet-restarts, tasks/run-application/run-replicated-stateful-application.md#drain-a-node, concepts/scheduling-eviction/taint-and-toleration.md#taint-based-evictions, tasks/debug/debug-cluster/_index.md#example-debugging-a-down-unreachable-node, concepts/workloads/pods/pod-lifecycle.md#pod-lifetime
- **hybrid_rerank** q022: expected concepts/architecture/garbage-collection.md#background-deletion, concepts/architecture/garbage-collection.md#foreground-deletion; got concepts/workloads/controllers/replicaset.md#deleting-just-a-replicaset, concepts/workloads/controllers/replicaset.md#deleting-a-replicaset-and-its-pods, concepts/workloads/controllers/deployment.md#label-selector-updates, concepts/workloads/controllers/deployment.md#clean-up-policy, tasks/access-application-cluster/connecting-frontend-backend.md#cleaning-up
- **hybrid_rerank** q025: expected concepts/cluster-administration/node-shutdown.md#configuring-graceful-node-shutdown; got concepts/workloads/pods/pod-termination.md#, concepts/workloads/pods/pod-lifecycle.md#pod-termination, concepts/workloads/pods/pod-lifecycle.md#kubelet-restarts, tasks/run-application/force-delete-stateful-set-pod.md#delete-pods, concepts/cluster-administration/node-shutdown.md#graceful-node-shutdown
- **hybrid_rerank** q027: expected concepts/overview/working-with-objects/names.md#dns-subdomain-names; got tasks/manage-kubernetes-objects/declarative-config.md#alternative-kubectl-apply-f-directory-prune, concepts/overview/working-with-objects/names.md#rfc-1035-label-names, concepts/overview/working-with-objects/names.md#names, concepts/overview/working-with-objects/names.md#, tasks/extend-kubernetes/custom-resources/custom-resource-definitions.md#validation

Latency here is in-process (no HTTP), sequential, on the dev container; see the bench report for the 512 MB container numbers.
