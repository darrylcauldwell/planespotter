FROM node:22-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS css-builder
WORKDIR /build
COPY package.json postcss.config.js ./
# The package registry: a build on a network that blocks npm's passes its mirror, and false
# when npm is not to verify the mirror's certificate.
ARG NPM_CONFIG_REGISTRY=https://registry.npmjs.org/
ARG NPM_CONFIG_STRICT_SSL
RUN npm install
COPY app/static/css/input.css app/static/css/input.css
COPY app/templates/ app/templates/
RUN npm run build:css

FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

LABEL org.opencontainers.image.source="https://github.com/darrylcauldwell/planespotter"
LABEL org.opencontainers.image.title="planespotter-frontend"
LABEL org.opencontainers.image.description="Planespotter Frontend - Web interface for aircraft tracking"
LABEL org.opencontainers.image.licenses="MIT"

WORKDIR /app

COPY requirements.txt .
# The package index: a build on a network that blocks PyPI passes its mirror, and the mirror's
# host when pip is not to verify its certificate.
ARG PIP_INDEX_URL=https://pypi.org/simple
ARG PIP_TRUSTED_HOST
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY --from=css-builder /build/app/static/css/output.css ./app/static/css/output.css

RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/healthz')"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--timeout-graceful-shutdown", "30"]
