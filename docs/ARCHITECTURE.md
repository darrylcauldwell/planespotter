# Planespotter Architecture

## Overview

Planespotter is a microservices application demonstrating modern cloud-native patterns. It tracks aircraft using real-time ADS-B data from the OpenSky Network.

## System Architecture

```
                                   ┌─────────────────┐
                                   │ Language model  │
                                   │   (llama.cpp)   │
                                   └────────▲────────┘
                                            │ 8080
                                            │
┌─────────┐      ┌──────────┐      ┌────────┴────────┐      ┌─────────────┐
│ Browser │──────│ Frontend │──────│   API Server    │──────│ PostgreSQL  │
│         │ 8080 │ (FastAPI)│ 8000 │   (FastAPI)     │ 5432 │             │
└─────────┘      └──────────┘      └────────┬────────┘      └─────────────┘
                                            │
                                            │ 6379
                                            ▼
                                   ┌─────────────────┐
                                   │     Valkey      │◄────── ADSB-Sync ──────► OpenSky API
                                   │  (Redis Cache)  │        (Python)    443   (External)
                                   └─────────────────┘
```

## Services

### Frontend
- **Technology**: FastAPI + Jinja2 + Tailwind CSS
- **Port**: 8080
- **Purpose**: Server-side rendered web interface
- **Features**:
  - Aircraft search with filters, or a plain-English question the model turns into them (Ask Planespotter)
  - Aircraft detail pages with live position and a description streamed from the model
  - Observability page (`/health`): each service's status and the model's measured times and tokens, beside the Grafana dashboards, or a link to VCF Operations when `VCF_OPERATIONS_URL` is set
  - Network connectivity visualization (`/connectivity`): every flow judged against its policy, with the deciding Antrea rule on Kubernetes, and a map of the hops in from the browser
  - Light/dark theme support

### API Server
- **Technology**: FastAPI + SQLAlchemy 2.0 (async)
- **Port**: 8000
- **Purpose**: REST API for aircraft data
- **Endpoints**:
  - `GET /api/v1/aircraft` - Search with pagination
  - `GET /api/v1/aircraft/{icao24}` - Aircraft details + live position
  - `POST /api/v1/ask` - A plain-English question turned into search filters (503 without a model)
  - `GET /api/v1/aircraft/{icao24}/story` - A streamed plain-English description (503 without a model)
  - `GET /api/v1/health` - Health dashboard data
  - `GET /api/v1/connectivity` - Network connectivity matrix
  - `POST /api/v1/connectivity/enforcement` - The Antrea rule that decides each flow
  - `GET /api/v1/ai/stats` - The model's answers, times and tokens by feature
  - `GET /health` - Liveness probe
  - `GET /health/ready` - Readiness probe
  - `GET /metrics` - Prometheus metrics

### ADSB-Sync
- **Technology**: Python asyncio + httpx
- **Purpose**: Background service polling OpenSky Network
- **Behavior**:
  - Polls OpenSky API every `POLL_INTERVAL` seconds: 30 by default, 30 minutes in docker-compose and the VCF overlay
  - Stores aircraft positions in Valkey with a `REDIS_TTL` TTL: 60 seconds by default, 35 minutes in docker-compose and the VCF overlay
  - Implements exponential backoff on a failed fetch, rate limiting (HTTP 429) included, up to `MAX_BACKOFF`
  - Anonymous API access (rate-limited)
  - Serves `/metrics` and its own connectivity probes, `/connectivity`, on port 9090

### Database (PostgreSQL)
- **Technology**: PostgreSQL 17
- **Port**: 5432
- **Purpose**: Persistent aircraft metadata storage
- **Data**: ~500,000 aircraft records from OpenSky dataset
- **Schema**: Single `aircraft_metadata` table with registration, manufacturer, model, operator, etc.
- **On VCF**: a Data Services Manager `PostgresCluster`, which a seed Job loads once; the api-server connects over TLS, checking the certificate against DSM's CA (`verify-ca`)

### Cache (Valkey)
- **Technology**: Valkey 8 (Redis-compatible)
- **Port**: 6379
- **Purpose**: Real-time aircraft position cache
- **Data Structure**: Key-value with `aircraft:{icao24}` keys
- **TTL**: ADSB-Sync's `REDIS_TTL`, set to outlast its poll interval

### Language model (optional)
- **Technology**: llama.cpp server with Qwen3 4B, on processor cores
- **Port**: 8080 (docker-compose publishes it on 8088)
- **Purpose**: OpenAI-compatible API behind Ask Planespotter and the aircraft descriptions
- **Configuration**: the api-server's `LLM_BASE_URL`; any OpenAI-compatible server will do. Unset, the AI endpoints answer 503 and the rest of the app works
- **On VCF**: llama.cpp in the app's namespace, on the cluster's `llm-pool` node, until a Private AI Services model endpoint can serve it

## Data Flow

### Aircraft Search
1. User enters search criteria in Frontend
2. Frontend calls API Server `/api/v1/aircraft`
3. API Server queries PostgreSQL for matching aircraft
4. API Server checks Valkey for each aircraft's airborne status
5. Results returned with `is_airborne` flag

### Aircraft Detail with Position
1. User clicks aircraft in search results
2. Frontend calls API Server `/api/v1/aircraft/{icao24}`
3. API Server fetches metadata from PostgreSQL
4. API Server fetches live position from Valkey
5. Combined response includes position if aircraft is tracked

### Position Updates
1. ADSB-Sync polls OpenSky Network API
2. Receives state vectors for all tracked aircraft
3. Stores each position in Valkey with TTL
4. Old positions expire automatically

### Ask Planespotter
1. User asks a question in plain English
2. Frontend calls API Server `POST /api/v1/ask`
3. API Server asks the language model for search filters, answered in a fixed JSON schema
4. Frontend shows the filters the model understood and searches with them

### Aircraft Description
1. User asks for a description on an aircraft's detail page
2. Frontend passes API Server's `/api/v1/aircraft/{icao24}/story` through to the browser as a stream
3. API Server gives the language model the aircraft's metadata and live position, and streams its answer as text

## Network Requirements

| Source | Destination | Port | Protocol | Required |
|--------|-------------|------|----------|----------|
| Browser | Frontend | 8080 | HTTP | Yes |
| Frontend | API Server | 8000 | HTTP | Yes |
| API Server | PostgreSQL | 5432 | TCP | Yes |
| API Server | Valkey | 6379 | TCP | Yes |
| API Server | Language model | 8080 | HTTP | For the AI features |
| API Server | ADSB-Sync | 9090 | HTTP | For the status and connectivity pages |
| API Server | Frontend | 8080 | TCP | For the status page |
| ADSB-Sync | Valkey | 6379 | TCP | Yes |
| ADSB-Sync | opensky-network.org | 443 | HTTPS | Yes |
| Language model | Docker Hub | 443 | HTTPS | On its first start, to fetch the model |

On VCF the database is Data Services Manager's, at its own address, and the api-server also
calls the Kubernetes API for the connectivity page's Traceflows; [ai/README.md](../ai/README.md)
lists what the cluster needs.

## Deployment Options

### Docker Compose (Development)
```bash
docker-compose up --build
```

### Kubernetes (Production)
```bash
kubectl apply -k kubernetes/
```

The Kubernetes deployment uses Kustomize and includes:
- Namespace isolation (`planespotter`)
- ConfigMaps for configuration, and Secrets for the database password
- Services for internal communication
- Deployments with health checks
- An Ingress for the frontend, written for ingress-nginx

It runs no language model, so the AI features are off until `LLM_BASE_URL` names one.

### VCF (VKS)
The `ai/` overlay runs the app on a VKS cluster, in the namespace `planespotter-ai`, with its
language model as llama.cpp beside it and its database on Data Services Manager. The lab's Argo
CD Service applies it, and applies `clusters/planespotter`, which makes the VKS cluster
`planespotter-01`, its add-ons and the DSM `PostgresCluster`, and readies the database for the app
on every sync. The lab builds the images with Tekton (`builds/`) and deploys each build through a
pull request that Kargo opens (`promotion/`). See [ai/README.md](../ai/README.md) and
[builds/README.md](../builds/README.md).

## Security Considerations

- No authentication (demo application)
- All services communicate over internal network
- External access only through Frontend (8080); docker-compose also publishes each service's port on the host, for development
- OpenSky API uses anonymous access (rate-limited)
- Database credentials via environment variables
- On VCF:
  - HTTPS through Avi, with a certificate from the lab's CA, which the lab writes into the frontend's TLS Secret
  - The database over TLS, verified against DSM's CA, as the app's own user rather than DSM's admin
  - The database password from the Secret Store, through External Secrets; none is in Git
  - The namespace's network policy in three layers: vDefend guardrails that NSX pushes into the cluster, the app's own Antrea rules (`ai/antrea-policy.yaml`), and a default deny (`ai/default-deny/`), a component that is off until the lab's Argo CD Application names it

## Monitoring

### Health Endpoints
- `/health` - Simple liveness (returns `{"status": "ok"}`)
- `/health/ready` - Checks database and cache connectivity
- `/api/v1/health` - Detailed service health with latencies

### Metrics
The API server and the frontend serve Prometheus metrics at `/metrics`, and ADSB-Sync on port
9090. docker-compose runs Prometheus, Grafana, Loki and Promtail beside the app; on VCF the
platform watches it, and the observability page links to VCF Operations.

### Connectivity Matrix
The `/api/v1/connectivity` endpoint tests TCP connectivity from the API server to:
- PostgreSQL (5432)
- Valkey (6379)
- The language model, when `LLM_BASE_URL` is set
- OpenSky Network (443), which a policy should deny it

It adds ADSB-Sync's own probes, and the connectivity page adds the frontend's. Each flow carries
its policy, allow or deny, and the page judges it: an allowed flow should connect and a denied one
be blocked. On Kubernetes with Antrea, `/api/v1/connectivity/enforcement` names the rule that
decides each flow, from an Antrea Traceflow of it.

This is useful for demonstrating network policies and micro-segmentation.
