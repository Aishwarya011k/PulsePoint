# PulsePoint 

[![CI](https://github.com/aishwarya011k/pulsepoint/actions/workflows/ci.yml/badge.svg)](https://github.com/aishwarya011k/pulsepoint/actions/workflows/ci.yml)

**AI-Powered Predictive Uptime Monitoring Platform**

PulsePoint monitors your services and predicts failures *before* they happen — not just alerting when something's already down, but detecting degradation trends early and explaining the likely root cause in plain English.

Built as a full production-style DevOps + AI platform: containerized microservices, event-driven architecture, GitOps deployment, full observability stack, and an AI engine that turns telemetry into predictions.

PulsePoint also monitors itself — the platform runs on the exact same DevOps stack it offers to monitor other services with.

---

##  Features

-  **Continuous monitoring** — register any URL/API/service for scheduled health checks
-  **Predictive detection** — AI flags degrading trends before full outage, not just downtime
-  **AI root-cause summaries** — plain-English explanations generated from logs at incident time
-  **Incident correlation** — links related degradations across multiple monitored services
-  **ChatOps alerting** — Slack/Discord notifications with AI-generated context
-  **Full observability dashboards** — uptime, latency, infra health, and AI model accuracy in Grafana
-  **GitOps-driven deployment** — every change to PulsePoint itself is deployed via ArgoCD, auditable via Git
-  **(Stretch) Auto-remediation** — trigger rollback via ArgoCD for connected user services

---

##  Architecture

```
Developer → CI (Jenkins/GitHub Actions) → manifests-repo → ArgoCD → Kubernetes
                                                                        │
                        ┌───────────────────────────────────────────────┤
                        │                                                │
              Frontend ── Backend API ── Postgres                 Prober Worker
                             │                                          │
                          Redis (cache)                          Kafka (checks)
                                                                          │
                                                                    AI Engine
                                                              (Redis rolling state,
                                                               anomaly/trend model)
                                                                          │
                                                                 Kafka (incidents)
                                                                    │        │
                                                            ChatOps Bot   Auto-Remediation
                                                            (Slack alert)   (ArgoCD rollback)

Prometheus + Loki scrape/aggregate everything → Grafana dashboards
```

Full architecture write-up with diagrams: [`docs/architecture.md`](docs/architecture.md)

---

##  Quick Start (Local Development)

### Three Independent Services

1. **backend-api/** — FastAPI REST API (Python)
2. **prober-worker/** — Background health check scheduler (Python) — publishes check events to Kafka
3. **checks-consumer/** — Consumer that reads the `checks` topic and persists checks/incidents to Postgres
4. **ai-engine/** — Lightweight Redis-window trend detector that publishes explained anomalies to `incidents`
5. **chatops-bot/** — Slack consumer for AI incident alerts
6. **frontend/** — React + Vite dashboard (TypeScript)

### Prerequisites

- **PostgreSQL 15+** (local install or `docker run postgres`)
- **Python 3.11+**
- **Node.js 18+**

### Run Locally in 3 Terminals

**Terminal 1: Backend API**
```bash
cd backend-api
cp .env.example .env
pip install -r requirements.txt
python main.py
# API runs at http://localhost:8000, docs at http://localhost:8000/docs
```

**Terminal 2: Prober Worker**
```bash
cd prober-worker
cp .env.example .env
pip install -r requirements.txt
python worker.py
# Checks targets every 60 seconds
```

### Running with Docker (single-machine via Docker Compose)

Prerequisites: Docker and Docker Compose installed locally.

1. Copy or verify service `.env` files (already included for local development):

```bash
# Optional: inspect defaults
cat backend-api/.env
cat prober-worker/.env
cat frontend/.env
```

2. Build and start the stack:

```bash
docker compose up --build
```

If host port `8000` is already in use, keep the existing service running and use an alternate API port:

```bash
BACKEND_API_PORT=8001 VITE_API_BASE_URL=http://localhost:8001 docker compose up --build
```

3. Verify services:

 - Backend API: http://localhost:8000/health
 - Frontend: http://localhost:3000

4. Tear down and remove volumes when finished:

```bash
docker-compose down -v
```

Notes:
- The frontend image is built with `VITE_API_BASE_URL` set at build time (default points to the `backend-api` service). If you need to change the API host without rebuilding the image, see the project notes — runtime reconfiguration requires a small client-side change.
- Postgres data is persisted in a named volume `pgdata` created by Compose.

The following section shows how to run the same stack on a local Kubernetes cluster using `kind`.

### Running with Kubernetes locally (kind)

Prerequisites: `docker`, `kind`, and `kubectl` installed.

1. Build images and bring up a local `kind` cluster, load images, and deploy manifests:

```bash
./scripts/local-cluster-up.sh
```

2. Confirm the stack is running:

```bash
kubectl get pods -n pulsepoint
kubectl get svc -n pulsepoint
```

3. Access services:

- Frontend (NodePort): http://localhost:30080
- Backend (port-forwarded by the script): http://localhost:8000/health

4. Tear down when finished:

```bash
./scripts/local-cluster-down.sh
```

---

## Cluster Bootstrap Order (IMPORTANT)

If the `kind` cluster is ever deleted and recreated, the following must be installed
in this order before `helm install` or `helm upgrade` will succeed:

1. Create the kind cluster:
  `kind create cluster --name pulsepoint --config scripts/kind-cluster-config.yaml`
2. Create the namespace: `kubectl create namespace pulsepoint`
3. Install the Strimzi Operator (provides Kafka CRDs):
  `kubectl create -f 'https://strimzi.io/install/latest?namespace=pulsepoint' -n pulsepoint --server-side`
4. Wait for the operator to be ready:
  `kubectl get pods -n pulsepoint -l name=strimzi-cluster-operator -w`
5. Install ArgoCD: `bash scripts/install-argocd-local.sh`
6. Install monitoring infrastructure: `bash scripts/install-monitoring-local.sh`
7. Only now install the application chart:
  `helm upgrade --install pulsepoint ./helm/pulsepoint -f ./helm/pulsepoint/values-dev.yaml -n pulsepoint`
8. Recreate the ArgoCD Application resource:
  `kubectl apply -f argocd/application.yaml`
9. Configure the optional AI and ChatOps secrets through GitOps values:
  `--set aiEngine.secrets.anthropicApiKey="$ANTHROPIC_API_KEY" --set chatopsBot.secrets.slackWebhookUrl="$SLACK_WEBHOOK_URL"`
10. Register PulsePoint's own health endpoint after the backend is reachable:
  `API_BASE_URL=http://localhost:8000 ./scripts/register-self-targets.sh`

Skipping steps 3-5 leaves the Kafka and KafkaTopic resources unreconciled, so no
broker pods are created. ArgoCD commands can also fail with misleading `not found`
or `permission denied` errors when its namespace and CRDs are missing.

## Observability

Prometheus, Grafana, Loki, and Promtail run in the separate `monitoring` namespace
because they are cluster-level infrastructure. The application chart stays in
`pulsepoint` and creates ServiceMonitors that select its three metrics Services.

Install the local stack after Strimzi and ArgoCD are ready:

```bash
bash scripts/install-monitoring-local.sh
```

The install uses 12-hour Prometheus retention, 48-hour Loki retention,
30-second scraping, conservative pod resources, and no node-exporter. Grafana
is available at http://localhost:3000 after:

```bash
kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80
```

Log in to a fresh local install with `admin` / `pulsepoint-local`, then change
the password for any shared or persistent cluster. Prometheus is available for
scrape debugging at http://localhost:9090:

```bash
kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090:9090
```

Use Prometheus **Status > Targets** to confirm `backend-api`, `prober-worker`,
and `checks-consumer` are `UP`. In Grafana, **PulsePoint - Application Health**
shows API rate and latency, worker checks, consumer throughput, target and
incident counts, and pod CPU/memory. **PulsePoint - Target Monitoring** shows
per-target uptime, response time, check outcomes, and open incidents. Use
Grafana **Explore**, select `Loki`, and query `{namespace="pulsepoint"}` for
centralized service logs.

For a memory-constrained machine, uninstall the stack when it is not needed:

```bash
helm uninstall loki -n monitoring
helm uninstall kube-prometheus-stack -n monitoring
```

The script can be made lighter by changing Prometheus retention to `6h` and its
memory limit to `384Mi`; `nodeExporter.enabled=false` is already set.

Verify the actual scrape and log paths after the application chart syncs:

```bash
kubectl -n monitoring get servicemonitors
curl -s http://localhost:9090/api/v1/targets | grep -E 'backend-api|prober-worker|checks-consumer'
kubectl -n monitoring logs daemonset/loki-promtail | grep pulsepoint
```

## Resetting the ArgoCD Admin Password

If login fails with `Invalid username or password` after a fresh install or cluster
recreation, reset it deterministically instead of reusing an old password:

1. Generate a fresh bcrypt hash with ArgoCD:
  `argocd account bcrypt --password '<your-chosen-password>'`
2. Patch both fields separately, pasting the hash from step 1 and using a current timestamp:

  ```bash
  kubectl -n argocd patch secret argocd-secret -p '{"stringData": {
    "admin.password": "<paste-hash-from-step-1>",
    "admin.passwordMtime": "2026-09-08T00:00:00Z"
  }}'
  ```

3. Restart the server:
  `kubectl -n argocd rollout restart deployment argocd-server`
4. Verify the fields are stored separately and are not concatenated:

  ```bash
  kubectl -n argocd get secret argocd-secret -o jsonpath='{.data.admin\.password}' | base64 -d
  kubectl -n argocd get secret argocd-secret -o jsonpath='{.data.admin\.passwordMtime}' | base64 -d
  ```

The first command must print only the bcrypt hash and the second only the timestamp.
Record the chosen password in a password manager; do not rely on
`argocd-initial-admin-secret`, which is removed after the first password change and
is regenerated after each fresh install.

## Troubleshooting: ArgoCD port-forward keeps dropping

`kubectl port-forward` stays alive only while its process runs in the foreground of
its dedicated terminal. Keep that terminal separate from other commands. A rollout
restart of `argocd-server` immediately breaks the existing tunnel because its pod is
replaced, so restart the port-forward afterward. If a command targeting
`localhost:8888` fails with `connection refused`, check that terminal first.

---

### Kafka Event Pipeline

PulsePoint now uses Kafka as the event backbone between the Prober Worker and Postgres. The flow is:

```text
Prober Worker -> Kafka checks topic -> checks-consumer -> Postgres checks/incidents tables
```

This keeps the probe loop focused on network checks and timing, while the consumer owns the database writes and incident transition logic. The AI Engine consumes `checks`, reads the existing Redis rolling window, and publishes deduplicated predictive anomalies to `incidents`; the ChatOps bot consumes those events.

### AI Engine

The AI Engine uses an explainable, resource-light detector. It compares the newest successful response time with the mean and standard deviation of older checks in the target's 20-check Redis window, and flags a latency spike when it exceeds the configured z-score threshold. It also flags a rising failure rate when more than 30% of the newest five checks fail. Each event includes the raw window, confidence, severity, and detector details.

Redis cooldown keys use `SET NX` with a 15-minute TTL by default, so a sustained problem does not produce one alert per check. The summarizer queries Loki for a bounded recent log excerpt associated with the target and calls Anthropic when `ANTHROPIC_API_KEY` is configured. The summary is carried on the Kafka incident event; the existing Postgres `checks`, `targets`, and `incidents` schema is unchanged. Provider failures do not block detection; the Kafka incident contains `AI summary unavailable` instead.

### ChatOps Alerting

The ChatOps bot consumes `incidents` and posts a Slack webhook message containing target ID/name, anomaly type, severity, confidence, summary, and the dashboard link. Set `chatopsBot.secrets.slackWebhookUrl` in the GitOps values repo. An empty webhook is valid for local development: incidents remain in Kafka and the bot logs that delivery is disabled.

For the portfolio demo, register the self target, point a target at the Phase 1 `flaky_server.py`, gradually increase its latency or failure rate, then inspect `kubectl logs deployment/ai-engine`, the `incidents` topic, and the Slack channel. Both new images are built by CI and deployed through the existing ArgoCD manifest update loop.

For local debugging, you can inspect Kafka from the Strimzi-managed broker pod:

```bash
kubectl -n pulsepoint get pods | grep kafka
kubectl -n pulsepoint exec -it <kafka-pod-name> -- /bin/bash

# Inside the pod
/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic checks --from-beginning
```

If the Strimzi CLI or UI is easier in your local setup, use that instead; the important part is that the raw `checks` messages remain visible for troubleshooting.

### Redis Usage

Starting with Phase 6, PulsePoint uses Redis for two distinct purposes:

#### 1. Dashboard Response Caching

The backend caches the results of dashboard reads (`GET /targets`, `GET /targets/:id`) to reduce unnecessary Postgres queries as the target count grows. Each cached response has a 10-second TTL (time-to-live):

- **Cache key format:** `targets:user:{user_id}` (list), `target:{target_id}:user:{user_id}` (detail)
- **TTL:** 10 seconds (long enough to meaningfully reduce Postgres load on a fast dashboard, short enough that updates feel responsive)
- **Cache invalidation:** Explicit, not time-based. When a target is created, deleted, or checked manually, the relevant cache keys are immediately deleted. This ensures the dashboard never shows stale data after an explicit user action.

**Verification:** Each cached response includes an `X-Cache` header indicating `HIT` or `MISS`. Watch this header while using the dashboard to confirm caching is working:

```bash
# From a browser console or curl
curl -H "Authorization: Bearer <token>" http://localhost:8000/targets -v
# Look for X-Cache: HIT or X-Cache: MISS in the response headers
```

#### 2. Rolling-Window State Store for AI Engine

After checks-consumer persists a check result to Postgres, it also pushes the result into a Redis list that maintains a rolling window of recent checks **per target**:

- **Data structure:** Redis List (LPUSH for newest, LTRIM to keep last 20)
- **Cache key format:** `target:{target_id}:recent_checks`
- **Content:** JSON-serialized check metadata: `{ status_code, response_time_ms, success, checked_at }`
- **Purpose:** Phase 8's AI Engine will consume this rolling window to detect degradation trends without re-querying Postgres for every target on every evaluation cycle. This is a foundation for predictive alerting.

**Debugging:** Inspect the rolling-window data with `redis-cli`:

```bash
# Port-forward Redis
kubectl port-forward svc/redis -n pulsepoint 6379:6379

# In another terminal, connect and inspect recent checks for target 1
redis-cli
> LRANGE target:1:recent_checks 0 -1
# Returns the last 20 checks (newest first) for target 1
```

**Fallback:** If Redis is unreachable, both the cache and rolling-window writing silently degrade — the backend falls back to direct Postgres queries (slightly slower for reads), and the consumer still persists checks to Postgres but skips the Redis write. The system remains fully functional without Redis; it's a performance optimization, not a critical dependency.

### Deploying with Helm

The PulsePoint stack is packaged as a Helm chart for easy, repeatable deployments across different environments (local, dev, production).

#### Prerequisites
- Kubernetes cluster running (e.g., `kind`, `k3d`, or a managed cluster like EKS/GKE)
- `kubectl` and `helm` (v3+) installed
- Local Docker images pre-built and loaded into the cluster (or available in a registry)

#### Chart Structure

```
helm/pulsepoint/
├── Chart.yaml              # Chart metadata
├── values.yaml             # Default values (local/dev-like)
├── values-dev.yaml         # Dev environment overrides
├── values-prod.yaml        # Production environment overrides (placeholder)
└── templates/
    ├── namespace.yaml
    ├── postgres/           # Database deployment, service, PVC, secret
    ├── backend-api/        # Backend API deployment, service, secret, configmap
    ├── prober-worker/      # Prober worker deployment, secret, configmap
    ├── checks-consumer/    # Checks consumer deployment, configmap, secret
    ├── ai-engine/          # Predictive detector deployment, configmap, secret
    ├── chatops-bot/        # Incident notifier deployment, configmap, secret
    ├── kafka/              # Strimzi Kafka CRs and topics (single-broker dev setup)
    └── frontend/           # Frontend deployment, service
```

#### Installation

**Option 1: Local Development (recommended for quick iteration)**
```bash
# Full clean reinstall of the namespace + chart
kubectl delete namespace pulsepoint
helm upgrade --install pulsepoint ./helm/pulsepoint \
  -f ./helm/pulsepoint/values-dev.yaml \
  -n pulsepoint \
  --create-namespace

# Verify the installation
kubectl get pods -n pulsepoint
kubectl get svc -n pulsepoint
```

**Option 2: Production-like (using prod overrides)**
```bash
helm upgrade --install pulsepoint ./helm/pulsepoint \
  -f ./helm/pulsepoint/values-prod.yaml \
  -n pulsepoint \
  --create-namespace
```

#### Customizing Values

All deployment parameters are exposed in `values.yaml`. To override specific settings without modifying the files:

```bash
# Override image tag for backend-api
helm upgrade --install pulsepoint ./helm/pulsepoint \
  -f ./helm/pulsepoint/values-dev.yaml \
  --set backendApi.image.tag=v1.2.3 \
  -n pulsepoint

# Override replica counts, resource limits, CORS origins, etc.
helm upgrade --install pulsepoint ./helm/pulsepoint \
  -f ./helm/pulsepoint/values-dev.yaml \
  --set backendApi.replicas=3 \
  --set backendApi.corsAllowedOrigins="{http://localhost:3000,https://api.example.com}" \
  -n pulsepoint
```

#### Secrets Management

By default, `values.yaml` includes plaintext passwords as placeholders (`aishu` for Postgres, hardcoded JWT secrets). **In production, do not commit plaintext secrets to Git.**

Instead, use one of these approaches:
1. **Helm secrets plugin:** `helm secrets` to encrypt/decrypt values files
2. **External secret store:** Use `ExternalSecrets` Operator or similar to fetch secrets from HashiCorp Vault, AWS Secrets Manager, etc.
3. **Override at deploy time:** 

```bash
helm upgrade --install pulsepoint ./helm/pulsepoint \
  -f ./helm/pulsepoint/values-prod.yaml \
  --set postgres.password="$(aws secretsmanager get-secret-value --secret-id postgres-password --query SecretString --output text)" \
  -n pulsepoint
```

#### Important Notes

- The `k8s/` directory (raw K8s manifests) is now superseded by `helm/pulsepoint/` and will be removed in a future cleanup phase.
- Frontend's `VITE_API_BASE_URL` is baked in at **Docker image build time**, not at deploy time. To change the API endpoint, rebuild the frontend image with a different `--build-arg VITE_API_BASE_URL=<new-url>`.
- Backend-api's `CORS_ALLOWED_ORIGINS` is templated via the `corsAllowedOrigins` array in `values.yaml`. Ensure your frontend's origin (e.g., `http://localhost:30080`) is included to avoid cross-origin errors.

### GitOps Deployment Flow

PulsePoint now uses a GitOps delivery loop instead of direct `helm upgrade --install` commands for normal deployments.

```text
git push (app code) → GitHub Actions CI (lint/test/build/scan/push image)
   → CI updates the dedicated manifests repo with the new image tag
   → ArgoCD detects the Git change → auto-syncs the cluster
   → New version is running, with zero manual kubectl/helm commands
```

#### How the manifests repo is updated

The CI workflow in `.github/workflows/ci.yml` performs the final GitOps step after the image pushes succeed:

1. Check out the separate `pulsepoint-manifests` repo using a `MANIFESTS_REPO_PAT` GitHub secret.
2. Update `dev/values.yaml` with the current short SHA for:
   - `backendApi.image.tag`
   - `proberWorker.image.tag`
  - `frontend.image.tag`
  - `checksConsumer.image.tag`
3. Commit the change and push it back to the manifests repo.

> The PAT should be a fine-grained or repository-scoped token with write access only to the `pulsepoint-manifests` repo, and should not be a broad personal access token with full account scope.

#### ArgoCD setup and local access

Install ArgoCD in the local cluster:

```bash
kubectl create namespace argocd
kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml --server-side
```

Get the initial admin password:

```bash
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath="{.data.password}" | base64 -d
```

Then port-forward the ArgoCD API server locally:

```bash
kubectl -n argocd port-forward svc/argocd-server 8888:443
```

Open `https://localhost:8888` in a browser and log in as `admin`.

#### Manual sync and verification

The ArgoCD application is defined in `argocd/application.yaml` and points to the `pulsepoint-manifests` repo's `dev/` path.

To trigger a sync manually:

```bash
argocd app sync pulsepoint
```

Or use the ArgoCD UI and select the application, then click `Sync`.

To verify the GitOps loop end-to-end:

1. Make a small code change in the PulsePoint app repo.
2. Push to `main`.
3. Watch GitHub Actions build, scan, push the image, then update the manifests repo.
4. ArgoCD detects the Git change and syncs the cluster automatically.
5. Confirm the running cluster reflects the new image without any direct `kubectl` or `helm` deploy commands.

> For a local `kind` cluster, the simplest migration path from the Phase 3 Helm install is to delete and recreate the `pulsepoint` namespace before applying the ArgoCD application, so ArgoCD owns the resources from the first sync cleanly.

---

4. Tear down when finished:

```bash
./scripts/local-cluster-down.sh
```

Notes:
- The `scripts/kind-cluster-config.yaml` configures port mappings so NodePort 30080 and backend port 8000 are accessible on `localhost` while testing with `kind`.
- Browser-to-backend communication requires an address reachable from your browser (the script port-forwards the backend to `localhost:8000`).


**Terminal 3: Frontend**
```bash
cd frontend
cp .env.example .env
npm install
npm run dev
# Dashboard at http://localhost:3000
```

### First Steps

1. **Register & Login** at http://localhost:3000
2. **Add a Target** (e.g., `https://httpbin.org/status/200`)
3. **Wait** for the Prober Worker to pick it up (~60s)
4. **View Results** in the dashboard
5. **Check Now** to trigger an immediate health check

### Test It

```bash
cd backend-api
pytest test_main.py -v
```

Full Phase 1 guide: [`docs/phase1.md`](phase1-setup.md) *(coming soon)*

---

##  Tech Stack

| Layer | Tools |
|---|---|
| **Containerization** | Docker |
| **Orchestration** | Kubernetes, Helm |
| **CI/CD** | GitHub Actions |
| **Container Registry** | GitHub Container Registry (ghcr.io) |
| **Security Scanning** | Trivy |
| **GitOps / CD** | ArgoCD, dedicated `manifests-repo` (Phase 4) |
| **Event Streaming** | Apache Kafka (Strimzi Operator) |
| **Caching / State** | Redis |
| **Database** | PostgreSQL |
| **Observability** | Prometheus, Grafana, Loki + Promtail |
| **AI/ML** | scikit-learn / statsmodels (anomaly & trend detection), LLM API (root-cause summarization) |
| **Backend** | FastAPI (Python) / Node.js |
| **Frontend** | React / Next.js |

---

##  Microservices

| Service | Responsibility |
|---|---|
| `frontend/` | Dashboard — manage targets, view status, incident timeline |
| `backend-api/` | Target CRUD, auth, serves dashboard data |
| `prober-worker/` | Runs scheduled health checks, publishes results to Kafka |
| `checks-consumer/` | Consumes `checks` topic and persists checks/incidents to Postgres |
| `ai-engine/` | Consumes metrics, predicts degradation, generates root-cause summaries |
| `chatops-bot/` | Sends AI-annotated incident alerts to Slack/Discord |
| `auto-remediation/` *(stretch)* | Triggers ArgoCD rollback for connected user services |

---

##  Repository Structure

```
pulsepoint/
├── services/
│   ├── frontend/
│   ├── backend-api/
│   ├── prober-worker/
│   ├── ai-engine/
│   ├── chatops-bot/
│   └── auto-remediation/
├── helm-charts/
│   ├── backend-api/
│   ├── frontend/
│   ├── prober-worker/
│   ├── ai-engine/
│   ├── kafka/
│   └── redis/
├── manifests-repo/          # separate repo in production — ArgoCD's source of truth
│   ├── dev/
│   ├── staging/
│   └── prod/
├── ci/
│   ├── Jenkinsfile
│   └── .github/workflows/
├── observability/
│   ├── prometheus/
│   ├── grafana/dashboards/
│   └── loki/
├── argocd/
│   └── application-sets.yaml
└── docs/
    └── architecture.md
```

---

## Getting Started (Local Development)

### Prerequisites
- Docker & Docker Compose
- `kind` or `k3d` (lightweight local Kubernetes)
- `kubectl`
- `helm`
- `argocd` CLI (optional, for GitOps workflow)

### 1. Clone the repo
```bash
git clone https://github.com/<your-username>/pulsepoint.git
cd pulsepoint
```

### 2. Spin up a local cluster
```bash
kind create cluster --name pulsepoint
kubectl cluster-info --context kind-pulsepoint
```

### 3. Install core infra (Kafka, Redis, Postgres)
```bash
helm install kafka helm-charts/kafka -n pulsepoint --create-namespace
helm install redis helm-charts/redis -n pulsepoint
helm install postgres helm-charts/postgres -n pulsepoint
```

### 4. Deploy application services
```bash
helm install backend-api helm-charts/backend-api -n pulsepoint
helm install frontend helm-charts/frontend -n pulsepoint
helm install prober-worker helm-charts/prober-worker -n pulsepoint
helm install checks-consumer helm-charts/checks-consumer -n pulsepoint
helm install ai-engine helm-charts/ai-engine -n pulsepoint
```

### 5. (Optional) Set up ArgoCD for GitOps deployment
```bash
kubectl create namespace argocd
kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml --server-side
kubectl apply -f argocd/application-sets.yaml
```

### 6. Access the dashboard
```bash
kubectl port-forward svc/frontend 3000:3000 -n pulsepoint
```
Visit `http://localhost:3000`

Full setup guide: [`docs/setup.md`](docs/setup.md)

---

## 🗺️ Roadmap

- [x] Core app: target registration, manual health checks
- [x] Dockerized services deployed to Kubernetes
- [x] Helm charts for all services (Phase 3)
- [x] CI pipeline (GitHub Actions) with linting, testing, build, Trivy scan, push (Phase 3)
- [x] GitOps deployment via ArgoCD (Phase 4)
- [x] Dedicated manifests repo for ArgoCD (Phase 4)
- [x] Kafka-based event pipeline for checks
- [x] Redis caching + AI rolling-window state
- [ ] Prometheus + Grafana + Loki observability
- [ ] AI trend/anomaly detection engine
- [ ] LLM-based root-cause summarization
- [ ] ChatOps alerting (Slack/Discord)
- [ ] Self-monitoring (PulsePoint monitors itself)
- [ ] Auto-remediation via ArgoCD rollback (stretch)

---

## Why PulsePoint

Most uptime tools alert *after* a service is already down. PulsePoint's AI engine watches trends in latency and error rates to flag likely incidents **before** full failure, and explains the probable cause using log correlation — instead of just "service is down, good luck."

---

## License

MIT License — see [`LICENSE`](LICENSE) for details.

---

## Contributing

Contributions welcome. Please open an issue to discuss significant changes before submitting a PR.

---

## Deploying to Render (free tier)

This is a lightweight second deployment target. It is intentionally independent of the Kubernetes/Helm deployment.

### Create the deployment

1. Create or sign in to a Render account and connect this GitHub repository.
2. In Render, choose **Blueprint** and select `render.yaml` from this repository.
3. Enter manual values when prompted:
   - `JWT_SECRET`: Render generates this value.
   - `INTERNAL_API_TOKEN`: create a private random value if you use internal API routes.
   - `CORS_ALLOWED_ORIGINS`: the public static-site URL, for example `https://pulsepoint-frontend.onrender.com`.
   - `VITE_API_BASE_URL`: the public backend URL. Vite builds this value into the browser bundle, so it must be the public HTTPS backend hostname, not a private Render hostname.
4. Apply the Blueprint. Render creates the free backend web service, static frontend, 1 GB Postgres database, and 25 MB Key Value instance.
5. Open the backend service and copy its public URL. Set `VITE_API_BASE_URL` to that exact URL, then manually redeploy the static site.
6. Set `CORS_ALLOWED_ORIGINS` to the static-site URL and redeploy the backend if needed.

The backend Docker entrypoint runs `Base.metadata.create_all` and the existing lightweight startup migrations before starting uvicorn. It fails loudly if database initialization fails. This project does not currently contain a full Alembic migration chain; startup initialization is the schema mechanism used for all deployment targets.

### Add keep-awake pinger

Primary approach: create a free cron at cron-job.org (or a similar external HTTPS scheduler) that sends `GET https://<your-backend>.onrender.com/health` every 10 minutes.

This is a workaround. PulsePoint cannot ping itself while its web process is asleep. Render cannot guarantee background probing while asleep, and checks may be skipped during cold starts or restarts. The long-term fix is a paid always-on Render web service or a paid background worker.

An optional `.github/workflows/keepalive.yml` workflow also pings every 10 minutes. Set repository variable `PULSEPOINT_BACKEND_URL` to the public backend URL. GitHub schedules can run late and may be disabled after a long repository inactivity period, so it is only a secondary pinger and must not replace the external service.

### Verify

1. Open `/health` on the backend; it should return `{"status":"ok"}` without a database query.
2. Open the static frontend and register a user.
3. Log in and add an HTTP target.
4. Wait for a scheduler cycle, then open the target detail or check history. Checks appear in Postgres without `prober-worker`.

The backend runs exactly one uvicorn worker. The embedded APScheduler runs in that process, and multiple workers or replicas would duplicate and race checks. Never enable the embedded prober on Kubernetes at the same time as the Kubernetes `prober-worker` against the same database.

### Free Postgres 30-day expiry

**Set a calendar reminder 30 days from database creation.** Render free Postgres expires 30 days after creation and has no automatic backups. Before expiry, choose either:

- Upgrade the database to a paid plan in the Render dashboard, or
- Export with `scripts/backup-render-db.sh`, create a new free database, restore the dump, and update `DATABASE_URL` for the backend.

Set `RENDER_DATABASE_URL` to the external Postgres connection string for backup purposes. It is never committed or hard-coded:

```bash
export RENDER_DATABASE_URL='postgresql://...'
./scripts/backup-render-db.sh
```

The script requires `pg_dump` and writes a timestamped custom-format dump under `backups/`.

### Render known limitations

- A free web service sleeps after about 15 minutes without HTTP or WebSocket traffic and may take about one minute to wake.
- The embedded prober can only run while the web process is awake. Check history has gaps during sleep, cold starts, and restarts.
- Free Postgres expires after 30 days, is limited to 1 GB, and has no backups.
- Free Key Value is 25 MB, in-memory, and loses data on restart.
- The free web service has an ephemeral filesystem and may restart at any time.
- Render may suspend a service that initiates an uncommonly high volume of outbound traffic. Embedded concurrency is capped at five probes per cycle.
- Static frontend variables are embedded at build time and require a rebuild after the backend public URL changes.

### Deployment target comparison

| Target | Services | Scheduling | Persistence |
| --- | --- | --- | --- |
| Kubernetes | Backend API, prober worker, Kafka consumer, Kafka, Redis, Postgres, Helm/ArgoCD, observability | Dedicated workers with Kafka | Kubernetes/Postgres storage |
| Render free tier | Static frontend, one backend web service with embedded prober, free Postgres, free Key Value | APScheduler inside one uvicorn worker | 1 GB expiring Postgres; ephemeral 25 MB cache |

The Kubernetes deployment instructions and Helm chart remain unchanged. `EMBEDDED_PROBER_ENABLED` defaults to `false`, so Kubernetes behavior is not changed.
