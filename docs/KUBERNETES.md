# Kubernetes Deployment Guide

## Overview

The Kubernetes manifests use Kustomize for configuration management. All resources are deployed to the `planespotter` namespace.

## Prerequisites

- Kubernetes cluster (1.25+)
- kubectl configured to access your cluster
- Container images available (see Building Images)

## Building Images

Build and tag images for your registry:

```bash
# Using GitHub Container Registry
REGISTRY=ghcr.io/your-username/planespotter

docker build -t $REGISTRY/db-install:latest ./db-install
docker build -t $REGISTRY/api-server:latest ./api-server
docker build -t $REGISTRY/frontend:latest ./frontend
docker build -t $REGISTRY/adsb-sync:latest ./adsb-sync

# Push images
docker push $REGISTRY/db-install:latest
docker push $REGISTRY/api-server:latest
docker push $REGISTRY/frontend:latest
docker push $REGISTRY/adsb-sync:latest
```

## Deployment

### Using Kustomize

```bash
# Preview what will be deployed
kubectl kustomize kubernetes/

# Deploy all resources
kubectl apply -k kubernetes/

# Check deployment status
kubectl get all -n planespotter
```

### Verifying Deployment

```bash
# Check pods are running
kubectl get pods -n planespotter

# Check services
kubectl get svc -n planespotter

# View logs
kubectl logs -n planespotter -l app=api-server
kubectl logs -n planespotter -l app=frontend
kubectl logs -n planespotter -l app=adsb-sync
```

## Manifest Structure

```
kubernetes/
├── kustomization.yaml      # Main Kustomize config
├── namespace.yaml          # planespotter namespace
├── base/
│   └── kustomization.yaml  # The same resources, for an overlay to build on
├── database/
│   ├── deployment.yaml     # PostgreSQL Deployment
│   ├── service.yaml        # ClusterIP service
│   ├── configmap.yaml      # Database config
│   ├── secret.yaml         # Database password
│   ├── pvc.yaml            # Persistent volume claim
│   └── seed-job.yaml       # Job that loads the aircraft data
├── cache/
│   ├── deployment.yaml     # Valkey deployment
│   └── service.yaml        # ClusterIP service
├── api-server/
│   ├── deployment.yaml     # API server deployment
│   ├── service.yaml        # ClusterIP service
│   ├── configmap.yaml      # Environment config
│   └── secret.yaml         # Database password
├── frontend/
│   ├── deployment.yaml     # Frontend deployment
│   ├── service.yaml        # ClusterIP service, port 80, and 8080 for the status page
│   ├── configmap.yaml      # Environment config
│   └── ingress.yaml        # ingress-nginx Ingress for planespotter.local
└── adsb-sync/
    ├── deployment.yaml     # Sync service deployment
    ├── service.yaml        # ClusterIP service on the metrics port, 9090
    └── configmap.yaml      # Sync configuration
```

## Configuration

### Updating Image References

Edit `kubernetes/kustomization.yaml` to set your registry:

```yaml
images:
  - name: planespotter-db
    newName: ghcr.io/your-username/planespotter/db-install
    newTag: latest
  - name: planespotter-api
    newName: ghcr.io/your-username/planespotter/api-server
    newTag: latest
  - name: planespotter-frontend
    newName: ghcr.io/your-username/planespotter/frontend
    newTag: latest
  - name: planespotter-adsb-sync
    newName: ghcr.io/your-username/planespotter/adsb-sync
    newTag: latest
```

### Environment Variables

Configuration is managed via ConfigMaps. Edit the configmap.yaml in each service folder to adjust settings. The database password is in the Secrets `postgres-secret` and `api-server-secret`.

The manifests run no language model, so Ask Planespotter and the aircraft descriptions answer 503. To turn them on, set `LLM_BASE_URL` in `api-server/configmap.yaml` to an OpenAI-compatible server; the [ai](../ai) overlay points it at a Private AI Services model endpoint ([ai/model.env](../ai/model.env)).

## Accessing the Application

### Port Forward (Development)

```bash
# Frontend
kubectl port-forward -n planespotter svc/frontend 8080:80

# API Server (for debugging)
kubectl port-forward -n planespotter svc/api-server 8000:8000
```

### LoadBalancer (Cloud)

The frontend's Service is ClusterIP. If your cluster supports LoadBalancer services:

```bash
kubectl patch svc -n planespotter frontend -p '{"spec":{"type":"LoadBalancer"}}'
kubectl get svc -n planespotter frontend
# Note the EXTERNAL-IP
```

### Ingress (Production)

The manifests include an Ingress, `frontend/ingress.yaml`, for ingress-nginx at `planespotter.local`. Set its host and `ingressClassName` for your cluster:

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: frontend-ingress
  namespace: planespotter
  annotations:
    nginx.ingress.kubernetes.io/rewrite-target: /
spec:
  ingressClassName: nginx
  rules:
  - host: planespotter.local
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            name: frontend
            port:
              number: 80
```

The VCF overlay replaces it with an Ingress for Avi (`avi-lb`), with TLS from a certificate the lab's CA issues and the lab writes into its Secret: [ai/ingress.yaml](../ai/ingress.yaml).

## Health Checks

The deployments include health checks:

- **API server**: liveness `/health`, which restarts the pod if unhealthy; readiness `/health/ready`, which removes it from service until the database and cache answer
- **Frontend**: `/healthz` for both
- **PostgreSQL** and **Valkey**: `pg_isready` and `valkey-cli ping`
- **ADSB-Sync**: none

## Scaling

```bash
# Scale API server
kubectl scale deployment api-server -n planespotter --replicas=3

# Scale frontend
kubectl scale deployment frontend -n planespotter --replicas=2
```

Note: PostgreSQL and Valkey are single-replica by default. For high availability, consider using managed services or operators.

## Cleanup

```bash
# Delete all resources
kubectl delete -k kubernetes/

# Or delete namespace (removes everything)
kubectl delete namespace planespotter
```

## Network Policies

For micro-segmentation demos, you can add NetworkPolicy resources to restrict traffic between services. Example:

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: api-server-policy
  namespace: planespotter
spec:
  podSelector:
    matchLabels:
      app: api-server
  policyTypes:
    - Ingress
    - Egress
  ingress:
    - from:
        - podSelector:
            matchLabels:
              app: frontend
      ports:
        - port: 8000
  egress:
    - to:
        - podSelector:
            matchLabels:
              app: postgres
      ports:
        - port: 5432
    - to:
        - podSelector:
            matchLabels:
              app: valkey
      ports:
        - port: 6379
    # The api-server finds both by name, so it needs DNS too.
    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: kube-system
          podSelector:
            matchLabels:
              k8s-app: kube-dns
      ports:
        - port: 53
          protocol: UDP
        - port: 53
          protocol: TCP
```

The connectivity page (`/connectivity`) probes each flow and shows whether a policy blocks the ones it should. The VCF overlay's policy is Antrea's, in three layers: vDefend guardrails that NSX pushes into the cluster, the app's own rules ([ai/antrea-policy.yaml](../ai/antrea-policy.yaml)), and a default deny ([ai/default-deny/](../ai/default-deny/)); [ai/README.md](../ai/README.md) describes them.
