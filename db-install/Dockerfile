# Not the postgres image: the seed needs psql and Python, not a server, and that image's gosu is
# built on Go 1.24.6, whose crypto/tls flaw CVE-2025-68121 Harbor's scan reports as Critical
# (Dec 2026); gosu's maintainer does not rebuild for a flaw in code gosu never calls.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libc6-dev libpq-dev && \
    rm -rf /var/lib/apt/lists/*

# The package index: a build on a network that blocks PyPI passes its mirror, and the mirror's
# host when pip is not to verify its certificate.
ARG PIP_INDEX_URL=https://pypi.org/simple
ARG PIP_TRUSTED_HOST
# psycopg2 built against Debian's libpq, not psycopg2-binary: that wheel bundles its own libpq
# and the libraries under it, from AlmaLinux 8, which Debian's updates never reach.
RUN pip install --no-cache-dir --prefix=/install psycopg2 pandas

FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

LABEL org.opencontainers.image.source="https://github.com/darrylcauldwell/planespotter"
LABEL org.opencontainers.image.title="planespotter-db-install"
LABEL org.opencontainers.image.description="Planespotter Database Seed - OpenSky aircraft data for PostgreSQL"
LABEL org.opencontainers.image.licenses="MIT"

RUN apt-get update && apt-get install -y --no-install-recommends \
    postgresql-client curl && \
    rm -rf /var/lib/apt/lists/*

COPY --from=builder /install /usr/local

# Download the OpenSky aircraft database
RUN mkdir -p /data && \
    curl -L -o /data/aircraftDatabase.csv \
    https://opensky-network.org/datasets/metadata/aircraftDatabase.csv

WORKDIR /seed
COPY --chmod=644 init.sql import.py ./
COPY --chmod=755 seed.sh ./

RUN useradd -m -u 1000 appuser
USER appuser

CMD ["/seed/seed.sh"]
