# Planespotter

A microservices demo application for tracking aircraft using real-time ADS-B data from OpenSky Network.

## Architecture

```
Browser → Frontend (8080) → API Server (8000) → PostgreSQL (5432)
                                             → Valkey (6379) ← ADSB-Sync → OpenSky API
                                             → Language model (8080)
```

### Services

| Service | Technology | Description |
|---------|------------|-------------|
| **Frontend** | FastAPI + Jinja2 + Tailwind CSS | Web interface for searching and viewing aircraft |
| **API Server** | FastAPI + SQLAlchemy 2.0 | REST API for aircraft data |
| **ADSB-Sync** | Python asyncio + httpx | Polls OpenSky Network for live positions |
| **Database** | PostgreSQL 17 | Aircraft metadata from OpenSky dataset |
| **Cache** | Valkey 8 | Real-time aircraft position cache |
| **Language model** | llama.cpp server, Qwen3 4B | OpenAI-compatible model behind Ask Planespotter and the aircraft descriptions; optional |

## Quick Start

### Prerequisites

- Docker and Docker Compose
- (Optional) Kubernetes cluster with kubectl

### Local Development with Docker Compose

```bash
# Build and start all services
docker-compose up --build

# Access the application
# Frontend: http://localhost:8080
# API Docs: http://localhost:8000/docs
# Language model (OpenAI API): http://localhost:8088/v1
# Grafana: http://localhost:3000
```

The first start also fetches the 2.5 GB model behind the AI features into the `llm_models`
volume; later starts reuse it. The model runs on processor cores and needs about 5 GB of the
Docker VM's memory.

For the AI features on VCF, with the app on VKS, the model as llama.cpp in the app's namespace
until Private AI Services can serve it, and the database on Data Services Manager, see
[ai/README.md](ai/README.md).

### Kubernetes Deployment

```bash
# Build container images
docker build -t planespotter-db:latest ./db-install
docker build -t planespotter-api:latest ./api-server
docker build -t planespotter-frontend:latest ./frontend
docker build -t planespotter-adsb-sync:latest ./adsb-sync

# Deploy with Kustomize
kubectl apply -k kubernetes/

# Check deployment status
kubectl get pods -n planespotter
```

## Features

- **Aircraft Search**: Search by registration, ICAO24, manufacturer, model, operator, owner, or whether it is airborne
- **Ask Planespotter**: Ask in plain English; the language model fills in the search filters
- **Aircraft Descriptions**: A short plain-English description of an aircraft, streamed from the language model
- **Live Position Tracking**: View real-time position data for airborne aircraft
- **Observability** (`/health`): The status of every service and the language model's measured times and tokens, beside the Grafana dashboards docker-compose runs, or a link to VCF Operations on VCF
- **Connectivity** (`/connectivity`): Probes each service's flows, judges each against its allow or deny policy, and on Kubernetes with Antrea names the rule that decides it
- **Auto-generated API Docs**: Interactive Swagger UI at `/docs`

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/aircraft` | Search aircraft with pagination |
| GET | `/api/v1/aircraft/{icao24}` | Get aircraft details with live position |
| POST | `/api/v1/ask` | Turn a plain-English question into search filters (needs a language model; 503 without one) |
| GET | `/api/v1/aircraft/{icao24}/story` | Stream a short plain-English description of an aircraft as text (needs a language model; 503 without one) |
| GET | `/health` | Liveness probe |
| GET | `/health/ready` | Readiness probe |
| GET | `/api/v1/health` | Detailed health status |
| GET | `/api/v1/connectivity` | Probe each flow from the API server and ADSB-Sync, with its policy |
| POST | `/api/v1/connectivity/enforcement` | Name the Antrea rule that decides each flow, through Traceflows (Kubernetes only) |
| GET | `/api/v1/ai/stats` | The language model's answers, times and tokens by feature, since the API server started |
| GET | `/metrics` | Prometheus metrics |

## Configuration

### Environment Variables

**API Server:**
| Variable | Default | Description |
|----------|---------|-------------|
| DATABASE_HOST | localhost | PostgreSQL host |
| DATABASE_PORT | 5432 | PostgreSQL port |
| DATABASE_NAME | postgres | Database name |
| DATABASE_USER | postgres | Database user |
| DATABASE_PASSWORD | postgres | Database password |
| DATABASE_SSL_ROOT_CERT | *(unset)* | Path to the CA certificate that signed the database's certificate. Set, the connection uses TLS and checks the certificate against it; unset, it is plain |
| DATABASE_SSLMODE | verify-full | With a CA certificate, `verify-full` also checks that the certificate names the host connected to, as libpq's sslmode does; `verify-ca` checks only that the CA signed it. Data Services Manager's certificate names the PostgresCluster's `dnsNames`, so `verify-full` needs the app to connect by one of them |
| REDIS_HOST | localhost | Redis host |
| REDIS_PORT | 6379 | Redis port |
| LLM_BASE_URL | *(unset)* | Base URL of any OpenAI-compatible server, e.g. `http://llm:8080/v1` for llama.cpp. Unset turns the AI features off |
| LLM_MODEL | default | Model name sent with each request; llama.cpp ignores it, Private AI Services and OpenAI route by it |
| LLM_API_KEY | *(unset)* | Bearer token, for servers that need one |
| LLM_TIMEOUT | 120 | Seconds to wait for the model |
| FRONTEND_HOST | frontend | Frontend host the status page checks, on port 8080 |
| ADSB_SYNC_HOST | adsb-sync | ADSB-Sync host, for the status page and ADSB-Sync's own connectivity probes |
| ADSB_SYNC_PORT | 9090 | ADSB-Sync's metrics port |
| POSTGRES_EXPORTER_HOST | postgres-exporter | Host the status page checks on port 9187; empty leaves the check out |
| VALKEY_EXPORTER_HOST | valkey-exporter | Host the status page checks on port 9121; empty leaves the check out |
| DEBUG | false | Logs every SQL statement |
| LOG_LEVEL | INFO | Logging level |

**Frontend:**
| Variable | Default | Description |
|----------|---------|-------------|
| API_SERVER_URL | http://localhost:8000 | API server URL |
| AI_TIMEOUT | 150 | Seconds to wait for the AI features; keep it above the API server's `LLM_TIMEOUT` |
| GRAFANA_URL | http://localhost:3000 | Grafana, whose dashboards the observability page embeds |
| VCF_OPERATIONS_URL | *(unset)* | Set, the observability page links to VCF Operations in place of Grafana |
| DATABASE_HOST | *(unset)* | Connectivity page only: the database, which a policy should deny the frontend. Unset leaves the probe out |
| DATABASE_PORT | 5432 | Its port |
| REDIS_HOST | *(unset)* | Connectivity page only: Valkey, which a policy should deny the frontend. Unset leaves the probe out |
| REDIS_PORT | 6379 | Its port |
| LLM_BASE_URL | *(unset)* | Connectivity page only: the language model, which a policy should deny the frontend. Unset leaves the probe out |
| LLM_LABEL | *(unset)* | What the connectivity page calls the model, such as `llama.cpp, in the cluster` |
| INGRESS_PATH | *(unset)* | The hops between the browser and the frontend, which the connectivity page draws, as `<name>\|<role>` separated by commas. Unset, the browser reaches the frontend directly |
| EDGE_FIREWALL_FILE | *(unset)* | A JSON file the platform writes with the gateway firewall rules one of those hops holds for the app's address, read at each request. Unset or absent, no hop shows rules |
| LOG_LEVEL | INFO | Logging level |

**ADSB-Sync:**
| Variable | Default | Description |
|----------|---------|-------------|
| REDIS_HOST | localhost | Redis host |
| REDIS_PORT | 6379 | Redis port |
| POLL_INTERVAL | 30 | Seconds between OpenSky polls |
| REDIS_TTL | 60 | Position data TTL in seconds |
| MAX_BACKOFF | 300 | Most seconds between polls after failed fetches; the wait doubles from `POLL_INTERVAL` |
| METRICS_PORT | 9090 | Port for `/metrics` and its connectivity probes, `/connectivity` |
| DATABASE_HOST | *(unset)* | Connectivity page only: the database, which a policy should deny ADSB-Sync. Unset leaves the probe out |
| DATABASE_PORT | 5432 | Its port |
| LLM_BASE_URL | *(unset)* | Connectivity page only: the language model, which a policy should deny ADSB-Sync. Unset leaves the probe out |
| LOG_LEVEL | INFO | Logging level |

Anonymous OpenSky access is rate limited, so docker-compose and the VCF overlay poll every 30
minutes: `POLL_INTERVAL` 1800, `REDIS_TTL` 2100 and `MAX_BACKOFF` 1800.

## Data Source

Aircraft metadata is sourced from [OpenSky Network](https://opensky-network.org/):
- Dataset: [Aircraft Database CSV](https://opensky-network.org/datasets/metadata/)
- Live positions: [OpenSky Network API](https://opensky-network.org/apidoc/)

The application uses anonymous API access which has rate limits. For production use, consider registering for an OpenSky account.

## Project Structure

```
planespotter/
├── .github/workflows/   # GitHub Actions CI/CD
├── api-server/          # FastAPI REST API
│   └── tests/           # pytest test suite
├── frontend/            # FastAPI + Jinja2 web UI
│   └── tests/           # pytest test suite
├── adsb-sync/           # OpenSky → Redis sync service
├── db-install/          # The database seed: OpenSky data, schema and import
├── kubernetes/          # Kubernetes Kustomize manifests
├── ai/                  # VCF overlay: the app and its model on VKS, its database on DSM
├── clusters/            # The VKS cluster and DSM database the lab's Argo CD applies
├── builds/              # Tekton pipelines that build the images in the lab
├── promotion/           # Kargo promotion of each build, through a pull request
├── buildpacks/          # The app built by Cloud Native Buildpacks
├── monitoring/          # Prometheus, Grafana, Loki and Promtail config for docker-compose
├── scripts/             # Digital Ocean droplet setup
├── docs/                # Architecture documentation
├── docker-compose.yaml  # Local development setup
├── docker-compose.ghcr.yaml  # From published images, for a Digital Ocean droplet
└── README.md
```

## Testing

```bash
# Run API server tests
cd api-server
pip install -r requirements-test.txt
pytest -v --cov=app

# Run frontend tests
cd ../frontend
pip install -r requirements-test.txt
pytest -v --cov=app
```

## CI/CD

The project uses GitHub Actions for continuous integration:
- **Tests**: Run on every push and pull request to `master` or `main`
- **Build**: On a push to `master`, container images built for amd64 and arm64 and pushed to GitHub Container Registry
- **Registry**: `ghcr.io/<owner>/planespotter/<service>`

On VCF the lab builds this branch's images itself: Tekton, on the lab's shared-services cluster,
builds each commit that changes a service and pushes the images to the lab's Harbor
([builds/README.md](builds/README.md)), and promoting the build in Kargo opens a pull request
that pins their digests in `ai/kustomization.yaml` ([promotion/](promotion/)). Merging it is the
deploy.

## Communication Matrix

| Source | Destination | Port | Purpose |
|--------|-------------|------|---------|
| Browser | Frontend | TCP/8080 | Web interface |
| Frontend | API Server | TCP/8000 | REST API calls |
| API Server | PostgreSQL | TCP/5432 | Aircraft metadata |
| API Server | Valkey | TCP/6379 | Live positions |
| API Server | Language model | TCP/8080 | Ask Planespotter and aircraft descriptions |
| API Server | ADSB-Sync | TCP/9090 | Status check and ADSB-Sync's connectivity probes |
| API Server | Frontend | TCP/8080 | Status check |
| ADSB-Sync | Valkey | TCP/6379 | Cache updates |
| ADSB-Sync | OpenSky API | TCP/443 | Fetch positions |
| Language model | Docker Hub | TCP/443 | Fetch the model on its first start |

## License

Copyright 2018 Yves Fauser. All Rights Reserved.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
