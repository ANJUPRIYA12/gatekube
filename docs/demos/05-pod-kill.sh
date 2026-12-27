#!/usr/bin/env bash
# Demo 5: kill an API pod while traffic flows; the Service keeps answering from the other pods and
# the pod is replaced. AI replies: none needed — the traffic is /search only.
# Traffic comes from a pod INSIDE the cluster (a port-forward would pin all traffic to one pod).
set -euo pipefail
NS="${NS:-gatekube}"
URL="${URL:-http://gatekube.gatekube.svc.cluster.local:8000}"
SELECTOR="${SELECTOR:-app.kubernetes.io/name=gatekube}"
kubectl -n "$NS" delete pod podkill-traffic --ignore-not-found >/dev/null
kubectl -n "$NS" run podkill-traffic --restart=Never --image=busybox:1.37 -- sh -c \
  "for i in \$(seq 1 120); do if wget -q -O /dev/null -T 5 '$URL/search?q=pod&version=v1.38&mode=hybrid'; then echo OK; else echo FAIL; fi; sleep 0.5; done"
kubectl -n "$NS" wait --for=condition=Ready pod/podkill-traffic --timeout=60s
sleep 10
victim=$(kubectl -n "$NS" get pod -l "$SELECTOR" -o jsonpath='{.items[0].metadata.name}')
echo "== $(date +%T) deleting $victim"
kubectl -n "$NS" delete pod "$victim" --wait=false
kubectl -n "$NS" wait --for=jsonpath='{.status.phase}'=Succeeded pod/podkill-traffic --timeout=180s
echo "== results of 120 requests (expect all or nearly all OK):"
kubectl -n "$NS" logs podkill-traffic | sort | uniq -c
kubectl -n "$NS" get pods -l "$SELECTOR"
kubectl -n "$NS" delete pod podkill-traffic --wait=false >/dev/null
