# Planespotter

A microservices demo application for tracking aircraft using real-time ADS-B data from OpenSky Network.

## Architecture

```
Browser → Frontend (8080) → API Server (8000) → PostgreSQL (5432)
                                             → Valkey (6379) ← ADSB-Sync → OpenSky API
```

### Services

| Service | Technology | Description |
|---------|------------|-------------|
| **Frontend** | FastAPI + Jinja2 + Bootstrap 5 | Web interface for searching and viewing aircraft |
| **API Server** | FastAPI + SQLAlchemy 2.0 | REST API for aircraft data |
| **ADSB-Sync** | Python asyncio + httpx | Polls OpenSky Network for live positions |
| **Database** | PostgreSQL 15 | Aircraft metadata from OpenSky dataset |
| **Cache** | Valkey 8 | Real-time aircraft position cache |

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
```

The first start also fetches the 2.5 GB model behind the AI features into the `llm_models`
volume; later starts reuse it. The model runs on processor cores and needs about 5 GB of the
Docker VM's memory.

For the AI features on VCF, with the app on VKS, the model on Private AI Services and the
database on Data Services Manager, see [ai/README.md](ai/README.md).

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

- **Aircraft Search**: Search by registration, ICAO24, manufacturer, model, operator, or owner
- **Live Position Tracking**: View real-time position data for airborne aircraft
- **Health Dashboard**: Monitor the status of all microservices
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

**Frontend:**
| Variable | Default | Description |
|----------|---------|-------------|
| API_SERVER_URL | http://localhost:8000 | API server URL |
| AI_TIMEOUT | 150 | Seconds to wait for the AI features; keep it above the API server's `LLM_TIMEOUT` |

**ADSB-Sync:**
| Variable | Default | Description |
|----------|---------|-------------|
| REDIS_HOST | localhost | Redis host |
| REDIS_PORT | 6379 | Redis port |
| POLL_INTERVAL | 30 | Seconds between OpenSky polls |
| REDIS_TTL | 60 | Position data TTL in seconds |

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
├── db-install/          # PostgreSQL with data import
├── kubernetes/          # Kubernetes Kustomize manifests
├── docs/                # Architecture documentation
├── docker-compose.yaml  # Local development setup
└── README.md
```

## Testing

```bash
# Run API server tests
cd api-server
pip install -r requirements-test.txt
pytest -v --cov=app

# Run frontend tests
cd frontend
pip install -r requirements-test.txt
pytest -v --cov=app
```

## CI/CD

The project uses GitHub Actions for continuous integration:
- **Tests**: Run on every push and pull request
- **Build**: Container images built and pushed to GitHub Container Registry
- **Registry**: `ghcr.io/<owner>/planespotter/<service>`

## Communication Matrix

| Source | Destination | Port | Purpose |
|--------|-------------|------|---------|
| Browser | Frontend | TCP/8080 | Web interface |
| Frontend | API Server | TCP/8000 | REST API calls |
| API Server | PostgreSQL | TCP/5432 | Aircraft metadata |
| API Server | Valkey | TCP/6379 | Live positions |
| ADSB-Sync | Valkey | TCP/6379 | Cache updates |
| ADSB-Sync | OpenSky API | TCP/443 | Fetch positions |

## License

Copyright 2018 Yves Fauser. All Rights Reserved.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
