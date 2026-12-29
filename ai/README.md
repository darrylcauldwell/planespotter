# Planespotter with AI on VCF

This overlay deploys Planespotter to a VKS cluster and connects it to a Data Services Manager
PostgreSQL, which holds the aircraft data, instead of running its own. The language model that
answers Ask Planespotter and writes the aircraft descriptions runs beside the app, as llama.cpp in
Private AI Services, through a model endpoint the lab's platform serves. Everything runs on
processor cores, with no GPU.

| Piece | Where it runs | What it is |
|---|---|---|
| frontend, api-server, adsb-sync, Valkey | this VKS namespace, `planespotter-ai` | the app, from `../kubernetes` |
| `db-seed.yaml` | this namespace, on every sync | a Job that loads the OpenSky aircraft data into the database once |
| the database | Data Services Manager | PostgreSQL 17: a `PostgresCluster` in a Supervisor namespace |
| its password | the Secret Store | the key-value secret `planespotter-01-db`, which External Secrets reads |
| the model | Private AI Services, on the Supervisor | Qwen3 4B Instruct 2507 on llama.cpp, a model endpoint the platform serves; [llm.yaml](llm.yaml) still runs Qwen3 4B in this namespace, unused, until it is retired |

Nothing in the application is specific to VCF. The api-server knows a database host and a model
URL, so the same images run against docker-compose's Postgres and llama.cpp on a laptop.

## What it needs

- A VKS cluster. The app's pods are small; the model's pod asks for three cores and 6 GiB, more
  than a `best-effort-medium` worker offers.
  [../clusters/planespotter](../clusters/planespotter) builds it with what it needs:
  - the `llm-pool` node, `best-effort-large`, which the model's pod selects by its label, and
    whose taint steers other pods to the workers
  - a default StorageClass, for the model's volume
  - the Avi Kubernetes Operator, which VCF installs, as its ingress controller (`avi-lb`)
  - External Secrets, and the vault-injector add-on VKS installs in every cluster
  - the Antrea–NSX adapter, enabled by an `AddonConfig` named `<cluster>-antrea` with
    `antreaNSX.enable: true` in the Supervisor namespace before the cluster is created
- A TLS Secret, `frontend-tls`, in the app's namespace: a certificate for the app's name from
  the lab's CA, which the lab's build writes before Argo CD applies this overlay.
- The lab's Harbor, which holds the images [../builds](../builds) builds, and nodes that trust
  the lab's root CA, which signed Harbor's certificate. Outbound HTTPS from the cluster to
  `opensky-network.org`, and, while the model runs here, to Docker Hub's `auth.docker.io`,
  `registry-1.docker.io` and `production.cloudfront.docker.com`.
- From the cluster's pods, the database's address on port 5432 and, once the model moves there,
  the Private AI Services address on 443. With DSM's network isolation on, a database admits only
  its organization's SNAT address and DSM's own, so any other source needs an Extra Clients entry.
- In the cluster's Supervisor namespace, through VCF Automation's Cloud Consumption Interface:
  - a DSM `PostgresCluster` at version 17 with `databaseName: planespotter` and `dnsNames`
    listing `postgres`, the name the app connects by:
    [../clusters/planespotter/postgres.yaml](../clusters/planespotter/postgres.yaml), which Argo
    CD applies with the cluster. Its infrastructure policy and storage policy are the platform's
    to patch in, since each build names them
  - the app user's password in the Secret Store, as the `KeyValueSecret` `planespotter-01-db`
    with the key `password`. The platform writes it, never Argo CD: the API ignores label
    selectors, so pruning would delete every key-value secret in the namespace
- Private AI Services' model endpoint, which the platform serves and publishes at its name with a
  certificate from the lab's CA, the local account's API token in the Secret Store as the
  key-value secret `planespotter-01-pais` with the key `token`, which the platform mints and writes,
  and that CA in the ConfigMap `planespotter-model-ca` in this namespace, which the platform
  writes before Argo CD applies this overlay.

## Build the images

The lab builds them: [../builds](../builds) watches this branch, and for each commit that changes
a service or the build it builds the four images from their Dockerfiles and pushes them to the
lab's Harbor. Promoting the build to the Stage `lab` in Kargo ([../promotion](../promotion)) opens
a pull request that pins their digests in [kustomization.yaml](kustomization.yaml). Merging
the pull request is the deploy. The overlay pins each image by digest, so the cluster runs what
was built rather than whatever a tag points at when a pod starts.

## How the database reaches the app

The app signs in as its own user, `planespotter`, never as DSM's admin, and nothing about the
database is in git:

- **Address and CA.** The cluster's Supervisor namespace holds the database; the cluster cannot
  see it. On every sync of [../clusters/planespotter](../clusters/planespotter), its
  `database-setup` Job reads the database's address and CA there and writes them into this
  namespace: the `EndpointSlice` behind the Service `postgres`, and the ConfigMap
  `planespotter-db-ca`.
- **The app's user.** The same Job creates `planespotter` as DSM's admin and sets its password
  from the Secret Store, through the Supervisor's vault injector.
- **The password, here.** External Secrets reads the same key-value secret into the Secret
  `planespotter-db` ([secret-store.yaml](secret-store.yaml),
  [external-secrets.yaml](external-secrets.yaml)), trusting the Secret Store by its self-signed
  certificate, which the platform writes into the Secret `secret-store-ca` here before Argo CD
  applies this overlay.
- **TLS.** The api-server, the seed Job and `database-setup` connect by the name `postgres`, which
  the PostgresCluster's `dnsNames` puts in the certificate, and check the certificate against
  DSM's CA with `verify-ca`, until the lab proves `verify-full`.

DSM's CA must carry a key usage: Python 3.13 refuses a CA certificate without one, although
`psql` accepts it, so the seed Job would load the data and the api-server would still fail to
connect. In the Supervisor namespace, `kubectl get secret pg-planespotter -o
jsonpath='{.data.ca\.crt}' | base64 -d | openssl x509 -noout -ext keyUsage` prints it.

## The model

The model is Private AI Services' model endpoint: Qwen3 4B Instruct 2507 on llama.cpp, which has
no reasoning mode, routed as `qwen/qwen3-4b-instruct-2507`. [model.env](model.env) names its
OpenAI-compatible URL and that routing name. The api-server signs in with the local account's API
token, which External Secrets reads from the Secret Store into the Secret `pais`
([external-secrets.yaml](external-secrets.yaml)), and checks the endpoint's certificate against
`LLM_CA_FILE`, the lab's root CA from the ConfigMap `planespotter-model-ca`, for that client
alone: `SSL_CERT_FILE` would change every client's. Under the default deny
([default-deny/](default-deny/)), the guardrails let the api-server, and only it, call the
endpoint's address.

The model ran in this namespace before: llama.cpp ([llm.yaml](llm.yaml)) with Qwen3 4B, on
planespotter-01's `llm-pool` node (`best-effort-large`, four cores), and `LLM_BASE_URL` was
`http://llm:8080/v1`. It still runs, unused, until `llm.yaml` and its generator leave
[kustomization.yaml](kustomization.yaml), `llm-to-docker-hub` leaves
[antrea-policy.yaml](antrea-policy.yaml), and `llm-pool` leaves the cluster.

## Deploy

Argo CD applies this directory to the cluster. `SUPERVISOR_NAMESPACE` in `secret-store.yaml` and
`external-secrets.yaml` is a placeholder for the generated name of the cluster's Supervisor
namespace, which the Application patches in. The api-server and the seed Job wait for
`planespotter-db` and `planespotter-db-ca` and start once both exist. Then:

```bash
kubectl -n planespotter-ai logs job/db-seed -f    # "Import complete!" after the data load
kubectl -n planespotter-ai get pods
```

## Open it

The frontend is published at https://planespotter.workloads.lab.dreamfold.dev through Avi,
which ends TLS with a certificate from the lab's CA ([ingress.yaml](ingress.yaml)). Avi's DNS
answers that name with the Ingress's address, and the lab's gateway forwards the `workloads`
subzone to it; trust the lab's root CA in the browser.

Before an audience, ask one question first. The first request makes the model read its
instructions and examples, which takes several times longer than every request after it.

## Show the micro-segmentation

The connectivity page, https://planespotter.workloads.lab.dreamfold.dev/connectivity, probes every
flow from the pod it starts in and judges it against its policy: an allowed flow should
connect, a denied one should be blocked. Its first row shows how your own request arrived:
the address of the last hop before the frontend, and the `X-Forwarded-For` and
`X-Forwarded-Proto` headers the hops added.

Each flow also names the rule that decides it, as Antrea's datapath applies it. Antrea applies
policy at each pod's own port on its node, so a flow from a pod meets its own egress rules and, to
another pod, the other's ingress rules, whichever nodes they run on. For each flow the api-server
creates an Antrea Traceflow: one SYN of the flow, injected at the probing pod's port, to a running
pod behind the destination's Service or to the destination's address, whose NetworkPolicy steps name
the policy and rule that let it on or dropped it. It deletes each Traceflow once read. The policy's
tier says whose rule it is: an `nsx-category-*` tier is a vDefend guardrail, which the page shows
in its own column, `application` the app's rule, and `baseline` the default deny. A request from
outside comes in through Avi's Service Engine, from an address, and a Traceflow starts at a pod: for
that row the api-server reads the vDefend policy NSX pushed into the cluster for the ingress rule
whose sources hold the address the request arrived from. Antrea's NetworkPolicyEvaluation API is not
used: it names only rules whose peers name the other pod through a group, so never the default deny.

The map above the table draws the same flows, and the hops in `INGRESS_PATH` between the browser
and the frontend: the lab's gateway, the NSX Edge whose Tier-0 the gateway peers with, and Avi.
Allowed flows are solid, green when they connect and red when blocked; denied flows dashed, grey
when blocked and amber when they connect; each badged with the deciding layer. The model's box
carries `LLM_LABEL` from `model.env`. The api-server asks with its own service account, which may
read Services, pods, EndpointSlices and Antrea's policies and groups, and create, read and delete
Traceflows, and nothing else ([api-server-rbac.yaml](api-server-rbac.yaml)); the app's rule
`api-server-to-kubernetes-api` lets it reach the Kubernetes API under the default deny. Outside
Kubernetes the page says Antrea was not asked.

The namespace's policy is in three layers, each with one owner, who writes it in their own tool.
Antrea evaluates the layers in this order, and the first rule that matches a flow decides it:

| Layer | Owner | Where it is written | Antrea tier |
|---|---|---|---|
| Guardrails | security admin | NSX, as vDefend rules that the Antrea–NSX adapter pushes into the cluster | `nsx-category-application` |
| The app's rules | developer | [antrea-policy.yaml](antrea-policy.yaml) | `application` |
| Default deny | platform engineer | [default-deny/](default-deny/) | `baseline` |

- **Guardrails** allow the flows between the app's tiers and out to the services it uses: frontend
  to api-server, api-server and adsb-sync to Valkey, api-server and `db-seed` to the database's
  address, and api-server to the model: the `llm` pod while the model runs here, a Private AI
  Services endpoint's address once the platform knows it. They also admit the load
  balancer, and only it, to the frontend: from the data
  networks of the Avi Service Engines that serve the cluster, which the platform reads from Avi.
  They hold allow rules only. NSX's tiers come before every native one, so a deny there would
  decide flows before the app's rules were reached. They are not in this repository: the platform
  writes them through NSX's API, for this cluster's Antrea container cluster, with groups that
  select the app's pods by namespace and label and the database, the model and the load balancer
  by address.
- **The app's rules** allow DNS for every pod; adsb-sync to OpenSky and the `llm` pod to Docker
  Hub by name, which the guardrails cannot express because NSX's Antrea groups match namespaces,
  pods, services and addresses, not domain names; the api-server's status checks of adsb-sync
  and the frontend; and the api-server to the Kubernetes API, for the connectivity page's rules.
- **The default deny** drops every other flow into or out of the namespace. It is a kustomize
  component that this overlay leaves out. The platform's Argo CD Application switches it on by
  naming it (`spec.source.kustomize.components: [default-deny]`), which the lab does by default,
  and only once the guardrails are in the cluster: applied before them, the deny would stop the
  flows they allow. Removing the component switches it off again.

A flow between two pods needs an allow on both sides, out of one pod and into the other, since the
default deny covers both directions. With the deny on, the connectivity page's denied flows, such as
the frontend to the database or the api-server to OpenSky, are dropped by it, since no layer allows
them; with it off, they connect, and the page shows them as not enforced.

Browse through the ingress address, not with `kubectl port-forward`: port-forward reaches the
pod through the Kubernetes API server and the kubelet, so its traffic never crosses the path the
policy protects.

## Observe it

The observability page, `/health`, shows the app's services, and the language model as the
api-server has measured it since it started: answers by feature, their average time and time to
first words, and tokens read and written. Beside docker-compose it embeds the Grafana stack that
runs there. Here there is none: the platform watches the app, so with `VCF_OPERATIONS_URL` set the
page links to VCF Operations instead, which shows the cluster's nodes, the namespace and each pod
and container. The lab turns pod and container monitoring on for the cluster.

## Upgrade

Commit a change to a service. The lab builds it; promote the build to the Stage `lab` in Kargo,
which opens a pull request with the new digests; merge it, and Argo CD rolls the app out.

## Change the model or where it runs

- **Another model.** While the model runs here, change `MODEL_REPOSITORY` and `MODEL_DIGEST` in
  [llm.yaml](llm.yaml). On Private AI Services, create another `ModelEndpoint` and set
  `LLM_MODEL` in `model.env` to its routing name. Private AI Services does not let an existing
  endpoint's fields change, so a new llama.cpp argument also means a new endpoint.
- **Another server.** Set `LLM_BASE_URL` in `model.env` to any OpenAI-compatible endpoint and
  give the `pais` Secret its token. The application does not change.
