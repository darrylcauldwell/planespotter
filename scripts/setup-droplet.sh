#!/bin/bash
#
# Planespotter - Digital Ocean Droplet Setup Script
# Run as root or with sudo on a fresh Ubuntu 22.04/24.04 Droplet
#
set -eo pipefail

REPO_URL="https://raw.githubusercontent.com/darrylcauldwell/planespotter/master"
ARCHIVE_URL="https://github.com/darrylcauldwell/planespotter/archive/refs/heads/master.tar.gz"
INSTALL_DIR="/opt/planespotter"

echo "=== Planespotter Setup ==="
echo ""

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    echo "Please run as root (sudo ./setup-droplet.sh)"
    exit 1
fi

# Install Docker if not present
if ! command -v docker &> /dev/null; then
    echo "Installing Docker..."
    curl -fsSL https://get.docker.com | sh
    systemctl enable docker
    systemctl start docker
    echo "Docker installed."
else
    echo "Docker already installed."
fi

# Create install directory
echo "Creating install directory..."
mkdir -p "$INSTALL_DIR"
cd "$INSTALL_DIR"

# Download docker-compose file, and the monitoring config it mounts from ./monitoring: Docker
# makes each missing mount an empty directory, and Prometheus, Loki and Promtail then fail.
echo "Downloading docker-compose configuration..."
curl -fsSL -o docker-compose.yaml "$REPO_URL/docker-compose.ghcr.yaml"
curl -fsSL "$ARCHIVE_URL" | tar -xzf - --strip-components=1 planespotter-master/monitoring

# Get droplet IP
DROPLET_IP=$(curl -s http://169.254.169.254/metadata/v1/interfaces/public/0/ipv4/address 2>/dev/null || hostname -I | awk '{print $1}')

# The observability page embeds Grafana from GRAFANA_URL, which the viewer's browser loads, so it
# is the droplet's address rather than the compose file's default of localhost.
if [ -n "$DROPLET_IP" ]; then
    GRAFANA_LINE="GRAFANA_URL=http://${DROPLET_IP}:3000"
else
    GRAFANA_LINE="# GRAFANA_URL=http://<droplet address>:3000"
fi

# Create .env file for any customizations
if [ ! -f .env ]; then
    cat > .env << EOF
# Planespotter Configuration
# Uncomment and modify as needed

# POSTGRES_PASSWORD=your-secure-password
# GRAFANA_ADMIN_PASSWORD=your-grafana-password
# LOG_LEVEL=INFO

# Where a browser reaches Grafana, whose dashboards the observability page embeds
${GRAFANA_LINE}
EOF
    echo "Created .env file for configuration."
fi

# Pull images
echo "Pulling container images (this may take a few minutes)..."
docker compose pull

# Start services
echo "Starting services..."
docker compose up -d

# Wait for services to be healthy
echo "Waiting for services to start..."
sleep 10

# Check status
echo ""
echo "=== Service Status ==="
docker compose ps

echo ""
echo "=== Setup Complete ==="
echo ""
echo "Planespotter is now running!"
echo ""
echo "Access the application at: http://${DROPLET_IP}:8080"
echo "API documentation at:      http://${DROPLET_IP}:8000/docs"
echo "Grafana at:                http://${DROPLET_IP}:3000"
echo ""
echo "Useful commands:"
echo "  cd $INSTALL_DIR"
echo "  docker compose logs -f      # View logs"
echo "  docker compose ps           # Check status"
echo "  docker compose down         # Stop services"
echo "  docker compose pull && docker compose up -d  # Update to latest"
echo ""
