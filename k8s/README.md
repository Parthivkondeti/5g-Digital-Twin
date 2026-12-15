# Phase 16: Kubernetes deployment

Translates the `docker-compose.yml` stack (MySQL, backend, frontend,
Prometheus, Grafana, Alertmanager) into Kubernetes manifests, plus one
addition Compose didn't need: a `Job` that runs the training pipeline
(Phases 6-9) once into a shared `PersistentVolumeClaim`, so the backend
Deployment and the
training Job are decoupled -- retraining a model no longer requires
rebuilding or restarting the API server.

This was built and reviewed for correctness (manifest schema, Service/DNS
wiring, image references) but **not applied against a live cluster** from
this environment -- there is no cluster here to apply it to. Treat it as
ready to run, not as something that has been run.

## Prerequisites

- Docker, already running (if you can run `docker compose up` for this
  project, you have this).
- `kubectl` and `kind` -- these steps use `kind` specifically (not
  minikube), because `kind`'s nodes are plain Docker containers, which is
  the lightest option and the one these exact commands are written for.

Install both on Ubuntu/Debian (what this was written against):

```bash
# kubectl
curl -LO "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl"
chmod +x kubectl && sudo mv kubectl /usr/local/bin/

# kind
curl -Lo ./kind https://kind.sigs.k8s.io/dl/v0.23.0/kind-linux-amd64
chmod +x ./kind && sudo mv ./kind /usr/local/bin/kind
```

(macOS: `brew install kubectl kind`. These two binaries could not be
downloaded or run from the sandboxed environment that built these
manifests -- no route to dl.k8s.io or any container registry from there
-- so this exact sequence has not been executed end-to-end by me. The
manifests themselves were validated by other means: every YAML file
parses, every `configMapRef`/`secretRef`/PVC reference resolves to a
resource that's actually defined, cross-checked with a script. Running
the commands below for real, once, is what turns that into a true "I
deployed this" rather than "I wrote and checked this.")

## Create the cluster

```bash
cd k8s
kind create cluster --name digital-twin --config kind-cluster-config.yaml
```

`kind-cluster-config.yaml` maps NodePorts 30080 (frontend) and 30081
(Grafana) onto `localhost` -- without it, `kubectl get nodes -o wide`
gives you an IP inside Docker's network that your browser can't reach.

## Build the images

```bash
cd ..   # repo root
docker build -f Dockerfile.backend -t digital-twin-backend:latest .
docker build -t digital-twin-frontend:latest ./frontend

kind load docker-image digital-twin-backend:latest --name digital-twin
kind load docker-image digital-twin-frontend:latest --name digital-twin
cd k8s
```

## Apply

```bash
# 1. Generate the real schema.sql ConfigMap (placeholder in 02-mysql.yaml
#    otherwise) and apply it over the placeholder:
kubectl create namespace digital-twin --dry-run=client -o yaml | kubectl apply -f -
kubectl create configmap mysql-schema --from-file=schema.sql=../db/schema.sql \
  -n digital-twin --dry-run=client -o yaml | kubectl apply -f -

# 2. Apply everything else
kubectl apply -k .

# 3. Wait for MySQL, then run the training pipeline once
kubectl wait --for=condition=available deployment/mysql -n digital-twin --timeout=120s
kubectl apply -f 03-training-job.yaml
kubectl wait --for=condition=complete job/digital-twin-training -n digital-twin --timeout=10m

# 4. Restart the backend so it picks up the freshly trained model
kubectl rollout restart deployment/backend -n digital-twin
```

## Reach it

With the `kind-cluster-config.yaml` port mappings above, these are reachable
directly on your host, no port-forward needed:

```
dashboard:     http://localhost:30080
grafana:       http://localhost:30081   (default login admin/admin)
```

(If you skip the kind config or use minikube instead, fall back to
`kubectl port-forward -n digital-twin svc/frontend 3000:80` and
`kubectl port-forward -n digital-twin svc/grafana 3001:3000`.)

## Tear down

```bash
kind delete cluster --name digital-twin
```

## What this does and doesn't replace

- **Replaces** docker-compose's single-host orchestration with a model
  that can span multiple nodes, self-heals a crashed container
  (`restartPolicy`/Deployment controllers), and separates "build a model"
  from "serve a model" (the training Job vs. the backend Deployment).
- **Does not** add autoscaling, an Ingress controller + TLS, a secret
  manager, or a StatefulSet for MySQL (a single-replica Deployment +
  Recreate strategy is used instead, which is simpler but has a brief
  downtime on every MySQL restart) -- reasonable next steps, scoped out
  here deliberately rather than silently.
- **The backend is pinned to 1 replica** -- see the comment in
  `04-backend.yaml`. The Digital Twin's state is a single JSON file with
  no locking, so running more than one backend pod would corrupt it.
  Scaling out would require moving that state into MySQL or Redis first.
