// Load-test queries. Written for load testing only: they are NOT eval questions and are never
// used to measure answer quality.
export const QUERIES = [
  'how do I scale a statefulset',
  'what is a pod disruption budget',
  'configure liveness and readiness probes',
  'create a secret from a file with kubectl',
  'how does the horizontal pod autoscaler decide replicas',
  'set resource requests and limits for a container',
  'what is a persistent volume claim',
  'drain a node safely before maintenance',
  'network policy to deny all ingress',
  'how to use init containers',
  'configure a pod to use a configmap',
  'what are taints and tolerations',
  'upgrade kubeadm cluster control plane',
  'run a job to completion',
  'what is a service of type nodeport',
  'debug a pod stuck in pending',
  'assign pods to nodes with node affinity',
  'what is the downward api',
  'rolling update of a deployment',
  'configure service accounts for pods',
];
export const VERSIONS = ['v1.38', 'v1.37', 'v1.36'];

export function pick(arr) {
  return arr[Math.floor(Math.random() * arr.length)];
}
