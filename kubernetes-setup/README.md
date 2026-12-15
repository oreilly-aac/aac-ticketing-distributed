# Kubernetes setup

Everything Sysops Squad D needs on the cluster that its own Helm chart does not install,
in the order to install it. The app builds, deploys and runs on a bare cluster with none of
this; each layer exists for the fitness functions that read it. Install a layer when a
fitness function calls for it, and no earlier.

| Layer | What it gives the agent | Fitness functions that need it |
|---|---|---|
| A local Kubernetes | the deployed configuration, the pods, the databases | 1, 2, 4, and the deterministic scripts |
| Istio (or Cilium with Hubble) | which service actually talked to which, over the wire | 3 and 5; the runtime corroboration in 1 |
| kube-prometheus-stack | the latency histograms and the mesh telemetry | 6 and 7; 3 and 5 read the mesh through it |
| Tempo | one ticket's journey as a trace across the broker | 6 and 8; publisher-consumer pairs in 3 and 5 |

The numbers are the entries in [`mcp-tools/README.md`](../mcp-tools/README.md), which also
holds the exact `claude -p` command for each. The versions below are the ones these
instructions were exercised against, on Docker Desktop Kubernetes and on kind.

## What the app chart assumes

The chart under `sysops-squad-d/charts/sysops-d/` is written against these names. Keep them,
or override the matching chart value.

| Assumption | Value | Chart value if you change it |
|---|---|---|
| Namespace of Prometheus, Grafana and Tempo | `observability` | `global.observability.otlpEndpoint` |
| Tempo Service and OTLP HTTP port | `tempo`, `4318` | `global.observability.otlpEndpoint` |
| Tempo query API, for the MCP server and Grafana | port `3200` | `TEMPO_URL` on the MCP server |
| Prometheus Operator reads PodMonitors from other namespaces | `podMonitorSelectorNilUsesHelmValues: false` | none: required |
| Grafana sidecar imports dashboards from every namespace, filed by folder | `searchNamespace: ALL`, `folderAnnotation: grafana_folder` | none: the dashboard does not appear otherwise |
| Istio profile | `demo` (`default` also works) | none |
| Namespace label for sidecar injection | `istio-injection=enabled` on `sysops-d` | none |

## 1. A local Kubernetes

kind, minikube, or Docker Desktop's Kubernetes, with `kubectl` and `helm` on the path. The
generated `sysops-squad-d/README.md` opens with a Prerequisites section that links each
install page. Every local distribution needs an explicit image-load step after building;
`sysops-squad-d/scripts/load-images.sh` does it.

## 2. Istio

Exercised against Istio 1.28 with the `demo` profile.

```bash
curl -L https://istio.io/downloadIstio | sh -     # then put istio-*/bin on your PATH
istioctl install --set profile=demo -y
kubectl create namespace sysops-d
kubectl label namespace sysops-d istio-injection=enabled
```

Label the namespace before `helm install`. If the app is already running, restart it once
after labeling so the sidecars are injected:

```bash
kubectl -n sysops-d rollout restart deployment
```

Verify: every pod in `sysops-d` reads `2/2` READY.

Cilium with Hubble is the mesh-free alternative for the runtime-flow readings; see
[`../fitness/dynamic/README.md`](../fitness/dynamic/README.md) and set `FLOW_SOURCE=hubble`
on the MCP server.

## 3. Prometheus and Grafana

Exercised against kube-prometheus-stack 88.6 (Prometheus Operator 0.93).

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm install kube-prometheus-stack prometheus-community/kube-prometheus-stack \
  -n observability --create-namespace -f values-kube-prometheus-stack.yaml
```

[`values-kube-prometheus-stack.yaml`](values-kube-prometheus-stack.yaml) holds the four
settings from the table above. Verify after the app is deployed and a ticket lifecycle has
run (`sysops-squad-d/scripts/walk-ticket-lifecycle.sh`):

```bash
kubectl -n observability port-forward svc/kube-prometheus-stack-prometheus 9090:9090 &
# in http://localhost:9090
count(up{job=~"sysops-d/.*"})            # 6: one PodMonitor target per service
count(up{job=~".*istio-proxy.*"})        # non-zero: the sidecar PodMonitor scrapes
sum(istio_requests_total{destination_workload_namespace="sysops-d"})   # non-zero
```

If the second or third query is empty, the sidecar PodMonitor is not scraping or the
namespace is not injected; `sysops-squad-d/README.md`, under Observability, explains why the
chart builds that PodMonitor's address from the pod IP.

## 4. Tempo

Exercised against the `grafana/tempo` chart 1.24 (Tempo 2.9).

```bash
helm repo add grafana https://grafana.github.io/helm-charts
helm repo update
helm install tempo grafana/tempo -n observability -f values-tempo.yaml
kubectl apply -f grafana-tempo-datasource.yaml
```

[`values-tempo.yaml`](values-tempo.yaml) opens the OTLP receivers the services export to.
[`grafana-tempo-datasource.yaml`](grafana-tempo-datasource.yaml) is the Grafana datasource
that makes traces queryable. It is a cluster resource, applied once, and the app chart
deliberately does not ship it: two deployments would each try to create a `Tempo`
datasource and collide. The kube-prometheus-stack datasource sidecar picks it up from the
`grafana_datasource: "1"` label.

Verify: walk a ticket lifecycle, then in Grafana, Explore with the Tempo datasource and
search `{resource.service.name="ticket-creation-service" && name="POST /tickets"}`. One
trace, twelve spans, three services.

## 5. Reaching Prometheus and Tempo from the agent

The MCP server reads both over port-forwards in a second terminal:

```bash
kubectl -n observability port-forward svc/kube-prometheus-stack-prometheus 9090:9090 &
kubectl -n observability port-forward svc/tempo 3200:3200 &
```

`PROM_URL` and `TEMPO_URL` on the server default to those two addresses; see
[`../mcp-tools/README.md`](../mcp-tools/README.md) for every setting.
