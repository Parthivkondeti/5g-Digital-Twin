# Phase 16: Kubernetes deployment

Translates the `docker-compose.yml` stack (MySQL, backend, frontend,
Prometheus, Grafana) into Kubernetes manifests, plus one addition Compose
didn't need: a `Job` that runs the training pipeline (Phases 6-9) once into
a shared `PersistentVolumeClaim`, so the backend Deployment and the
training Job are decoupled -- retraining a model no longer requires
rebuilding or restarting the API server.

This was built and reviewed for correctness (manifest schema, Service/DNS
wiring, image references) but **not applied against a live cluster** from
this environment -- there is no cluster here to apply it to. Treat it as
ready to run, not as something that has been run.

## Prerequisites

- A Kubernetes cluster. For local testing: [kind](https://kind.sigs.k8s.io/)
  or [minikube](https://minikube.sigs.k8s.io/).
- `kubectl`, and `kustomize` (or `kubectl apply -k`, which has it built in).
- The backend and frontend images built locally and loaded into the
  cluster's image store (kind: `kind load docker-image ...`; minikube:
  build against `minikube docker-env`) -- these manifests use
  `imagePullPolicy: IfNotPresent` and a `:latest` tag on purpose, assuming
  a local image rather than a registry push.

## Build the images

```bash
docker build -f Dockerfile.backend -t digital-twin-backend:latest .
docker build -t digital-twin-frontend:latest ./frontend

# kind only:
kind load docker-image digital-twin-backend:latest
kind load docker-image digital-twin-frontend:latest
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

```bash
kubectl get nodes -o wide   # find a node IP
# dashboard: http://<node-ip>:30080
# grafana:   http://<node-ip>:30081  (default login admin/admin)
```

Or, without NodePort: `kubectl port-forward -n digital-twin svc/frontend 3000:80`.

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
