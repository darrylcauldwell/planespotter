# Development Guide

## Prerequisites

- Python 3.12+ (the images run 3.13)
- Docker and Docker Compose
- (Optional) kubectl for Kubernetes deployment

## Local Development

### Running with Docker Compose

The easiest way to run the full application:

```bash
# Start all services
docker-compose up --build

# Start in detached mode
docker-compose up -d --build

# View logs
docker-compose logs -f

# Stop services
docker-compose down

# Stop and remove volumes
docker-compose down -v
```

`docker-compose down -v` also removes the `llm_models` volume, so the next start fetches the
2.5 GB model again.

### Access Points

| Service | URL |
|---------|-----|
| Frontend | http://localhost:8080 |
| API Server | http://localhost:8000 |
| API Docs (Swagger) | http://localhost:8000/docs |
| API Docs (ReDoc) | http://localhost:8000/redoc |
| Language model (OpenAI API) | http://localhost:8088/v1 |
| ADSB-Sync metrics | http://localhost:9091/metrics |
| Grafana | http://localhost:3000 |
| Prometheus | http://localhost:9090 |

## Running Tests

### API Server Tests

```bash
cd api-server

# Install test dependencies
pip install -r requirements-test.txt

# Run tests
pytest -v

# Run with coverage
pytest --cov=app --cov-report=term-missing

# Run specific test file
pytest tests/test_endpoints.py -v
```

### Frontend Tests

```bash
cd frontend

# Install test dependencies
pip install -r requirements-test.txt

# Run tests
pytest -v

# Run with coverage
pytest --cov=app --cov-report=term-missing
```

### Running Tests in Docker

If your local Python version is < 3.12:

```bash
# API Server
docker run --rm -v "$(pwd)/api-server:/app" -w /app python:3.13-slim \
  bash -c "pip install -r requirements-test.txt && pytest -v"

# Frontend
docker run --rm -v "$(pwd)/frontend:/app" -w /app python:3.13-slim \
  bash -c "pip install -r requirements-test.txt && pytest -v"
```

## Project Structure

### API Server

```
api-server/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI application
│   ├── config.py            # Settings from environment
│   ├── database.py          # SQLAlchemy async setup, and TLS to the database
│   ├── metrics.py           # Prometheus metrics
│   ├── models/
│   │   └── aircraft.py      # SQLAlchemy models
│   ├── schemas/
│   │   ├── aircraft.py      # Pydantic schemas
│   │   ├── ask.py           # Ask Planespotter's question and filters
│   │   └── health.py        # Health check schemas
│   ├── services/
│   │   ├── aircraft.py      # Business logic
│   │   ├── redis_client.py  # Valkey/Redis client
│   │   ├── llm.py           # OpenAI-compatible language model client
│   │   ├── ask.py           # Question to search filters
│   │   ├── story.py         # Aircraft descriptions
│   │   └── antrea.py        # Antrea Traceflows for the connectivity page
│   └── routers/
│       ├── aircraft.py      # Aircraft endpoints
│       ├── ask.py           # Ask endpoint
│       ├── story.py         # Description endpoint
│       └── health.py        # Health, connectivity and AI stats endpoints
├── tests/
│   ├── conftest.py          # Shared fixtures
│   ├── test_endpoints.py    # API endpoint tests
│   ├── test_aircraft_service.py
│   ├── test_redis_client.py
│   ├── test_database.py
│   ├── test_ask.py
│   ├── test_story.py
│   ├── test_connectivity.py
│   └── test_antrea.py
├── requirements.txt
├── requirements-test.txt
└── pytest.ini
```

### Frontend

```
frontend/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI application
│   ├── config.py            # Settings
│   ├── routers/
│   │   └── pages.py         # Page routes
│   ├── services/
│   │   ├── api_client.py    # API server client
│   │   └── connectivity.py  # The frontend's own connectivity probes
│   ├── templates/           # Jinja2 templates
│   │   ├── base.html
│   │   ├── index.html
│   │   ├── search.html
│   │   ├── details.html
│   │   ├── health.html
│   │   └── connectivity.html
│   └── static/
│       ├── css/
│       │   └── input.css    # Tailwind source, built to output.css with the light/dark theme
│       └── img/             # Architecture diagrams
├── tests/
│   ├── conftest.py
│   ├── test_api_client.py
│   ├── test_routes.py
│   ├── test_ask.py
│   ├── test_story.py
│   └── test_connectivity.py
├── package.json             # Tailwind build: npm run build:css
├── postcss.config.js
├── requirements.txt
├── requirements-test.txt
└── pytest.ini
```

## Environment Variables

### API Server

| Variable | Default | Description |
|----------|---------|-------------|
| DATABASE_HOST | localhost | PostgreSQL host |
| DATABASE_PORT | 5432 | PostgreSQL port |
| DATABASE_NAME | postgres | Database name |
| DATABASE_USER | postgres | Database user |
| DATABASE_PASSWORD | postgres | Database password |
| DATABASE_SSL_ROOT_CERT | *(unset)* | CA certificate that signed the database's certificate. Set, the connection uses TLS; unset, it is plain |
| DATABASE_SSLMODE | verify-full | With a CA certificate: `verify-full` also checks the certificate names the host connected to, `verify-ca` only that the CA signed it |
| REDIS_HOST | localhost | Valkey/Redis host |
| REDIS_PORT | 6379 | Valkey/Redis port |
| LLM_BASE_URL | *(unset)* | Base URL of any OpenAI-compatible server, e.g. `http://llm:8080/v1`. Unset turns the AI features off |
| LLM_MODEL | default | Model name sent with each request |
| LLM_API_KEY | *(unset)* | Bearer token, for servers that need one |
| LLM_TIMEOUT | 120 | Seconds to wait for the model |
| FRONTEND_HOST | frontend | Frontend host the status page checks, on port 8080 |
| ADSB_SYNC_HOST | adsb-sync | ADSB-Sync host, for the status page and ADSB-Sync's connectivity probes |
| ADSB_SYNC_PORT | 9090 | ADSB-Sync's metrics port |
| POSTGRES_EXPORTER_HOST | postgres-exporter | Host the status page checks on port 9187; empty leaves the check out |
| VALKEY_EXPORTER_HOST | valkey-exporter | Host the status page checks on port 9121; empty leaves the check out |
| DEBUG | false | Logs every SQL statement |
| LOG_LEVEL | INFO | Logging level |

### Frontend

| Variable | Default | Description |
|----------|---------|-------------|
| API_SERVER_URL | http://localhost:8000 | API server URL |
| AI_TIMEOUT | 150 | Seconds to wait for the AI features; keep it above the API server's `LLM_TIMEOUT` |
| GRAFANA_URL | http://localhost:3000 | Grafana, whose dashboards the observability page embeds |
| VCF_OPERATIONS_URL | *(unset)* | Set, the observability page links to VCF Operations in place of Grafana |
| DATABASE_HOST, DATABASE_PORT | *(unset)*, 5432 | Connectivity page only: a flow a policy should deny the frontend. Unset leaves the probe out |
| REDIS_HOST, REDIS_PORT | *(unset)*, 6379 | Connectivity page only, as above |
| LLM_BASE_URL | *(unset)* | Connectivity page only, as above |
| LLM_LABEL | *(unset)* | What the connectivity page calls the model |
| INGRESS_PATH | *(unset)* | The hops the connectivity page draws between the browser and the frontend, as `<name>\|<role>` separated by commas |
| EDGE_FIREWALL_FILE | *(unset)* | A JSON file of the gateway firewall rules one of those hops holds for the app's address; unset or absent, no hop shows rules |
| LOG_LEVEL | INFO | Logging level |

### ADSB-Sync

| Variable | Default | Description |
|----------|---------|-------------|
| REDIS_HOST | localhost | Valkey/Redis host |
| REDIS_PORT | 6379 | Valkey/Redis port |
| POLL_INTERVAL | 30 | Seconds between polls; docker-compose sets 1800 (30 min) |
| REDIS_TTL | 60 | Position TTL in seconds; docker-compose sets 2100 (35 min) |
| MAX_BACKOFF | 300 | Maximum backoff after failed fetches; docker-compose sets 1800 |
| METRICS_PORT | 9090 | Port for `/metrics` and `/connectivity` |
| DATABASE_HOST, DATABASE_PORT | *(unset)*, 5432 | Connectivity page only: a flow a policy should deny ADSB-Sync. Unset leaves the probe out |
| LLM_BASE_URL | *(unset)* | Connectivity page only, as above |
| LOG_LEVEL | INFO | Logging level |

## Adding New Features

### Adding a New API Endpoint

1. Create/update schema in `api-server/app/schemas/`
2. Add business logic in `api-server/app/services/`
3. Add route in `api-server/app/routers/`
4. Register router in `api-server/app/main.py`
5. Add tests in `api-server/tests/`

### Adding a New Frontend Page

1. Create template in `frontend/app/templates/`
2. Add route in `frontend/app/routers/pages.py`
3. Update API client if needed in `frontend/app/services/api_client.py`
4. Add tests in `frontend/tests/`

## Troubleshooting

### OpenSky API Rate Limiting

If you see HTTP 429 errors in adsb-sync logs:
- The service uses exponential backoff automatically
- docker-compose polls every 30 minutes to avoid rate limits; the service's own default is 30 seconds
- Consider registering for an OpenSky account for higher limits

### Language Model Issues

Ask Planespotter and the aircraft descriptions fail until the model is up. The first start
fetches the 2.5 GB model, and the model needs about 5 GB of the Docker VM's memory.

```bash
# Watch the model's fetch
docker-compose logs -f llm-model

# Check the model has loaded: 503 while it loads, 200 once it answers
curl -i http://localhost:8088/health
```

### Database Connection Issues

```bash
# Check if PostgreSQL is running
docker-compose ps postgres

# View PostgreSQL logs
docker-compose logs postgres

# Connect directly
docker-compose exec postgres psql -U postgres
```

### Redis/Valkey Connection Issues

```bash
# Check if Valkey is running
docker-compose ps valkey

# Connect directly
docker-compose exec valkey valkey-cli ping
```
