"""Which network policy rule decides each flow of the connectivity page, as Antrea's datapath says.

Antrea applies policy at each pod's own port on its node's Open vSwitch, so a flow from a pod meets
the egress rules of its source and, to another pod, the ingress rules of its destination, whichever
nodes they run on. A Traceflow injects one packet of the flow at the source pod's port and reports
what each step of the datapath did with it; a NetworkPolicy step names the policy and rule that
forwarded or dropped it. The tier of that policy says whose rule it is: vDefend's, which NSX pushes
into the nsx-category tiers, the app's own, or the platform's default deny in the baseline tier.

Antrea's NetworkPolicyEvaluation API is not used: it finds only rules whose peers name the other
pod through a group, so it never names the default deny, whose rules have no peers, nor a rule
whose peers are addresses.

Plain HTTP with the pod's service account, as llm.py talks to the model, so the image needs no
Kubernetes client.
"""
import asyncio
import ipaddress
import socket
import ssl
import uuid
from pathlib import Path

import httpx

ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")
API = "https://kubernetes.default.svc"
TRACEFLOWS = "/apis/crd.antrea.io/v1beta1/traceflows"
CLUSTER_POLICIES = "/apis/crd.antrea.io/v1beta1/clusternetworkpolicies"
CLUSTER_GROUPS = "/apis/crd.antrea.io/v1beta1/clustergroups/{name}"
POLICY_PATHS = {
    "AntreaClusterNetworkPolicy": "/apis/crd.antrea.io/v1beta1/clusternetworkpolicies/{name}",
    "AntreaNetworkPolicy": "/apis/crd.antrea.io/v1beta1/namespaces/{namespace}/networkpolicies/{name}",
}
ACTIONS = {"Forwarded": "Allow", "Dropped": "Drop", "Rejected": "Reject"}
# Antrea marks the packets of each running Traceflow with a tag of its own, of which it has few, so
# the flows are traced a few at a time.
CONCURRENT_TRACES = 4
TRACE_SECONDS = 6


def layer(tier: str | None, action: str | None) -> str:
    """Whose rule decides a flow, from the tier of its policy; none when no rule applies."""
    if tier is None:
        return "none"
    if tier.startswith("nsx-category-"):
        return "vdefend"
    if tier == "application":
        return "app"
    if tier == "baseline" and action in ("Drop", "Reject"):
        return "default-deny"
    return tier


def service_name(host: str | None, namespace: str) -> str | None:
    """The Service a host names in this namespace, by short or cluster name; None for any other."""
    if not host:
        return None
    parts = host.rstrip(".").split(".")
    if len(parts) == 1:
        return parts[0]
    if len(parts) >= 3 and parts[1] == namespace and parts[2] == "svc":
        return parts[0]
    return None


def policy_ref(text: str) -> dict:
    """A Traceflow's policy, <type>:<name> for a cluster-wide one and <type>:<namespace>/<name>."""
    kind, _, ref = text.partition(":")
    namespace, _, name = ref.rpartition("/")
    return {"type": kind, "namespace": namespace or None, "name": name}


async def resolve(host: str) -> str:
    """An IPv4 address of a name outside the cluster."""
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, family=socket.AF_INET,
                                                         type=socket.SOCK_STREAM)
    return infos[0][4][0]


class Antrea:
    """Asks Antrea, through the Kubernetes API, which rule decides each flow."""

    def __init__(self, account: Path = ACCOUNT, transport: httpx.AsyncBaseTransport | None = None,
                 resolver=resolve, poll: float = 0.5):
        self._account = account
        self._transport = transport
        self._resolve = resolver
        self._poll = poll

    def available(self) -> bool:
        """Whether this pod has a service account to ask with: not so outside Kubernetes."""
        return (self._account / "token").is_file()

    async def decide(self, flows: list[dict]) -> dict[str, dict]:
        """Each flow's deciding rule by its id. A flow takes its source pod, destination host and
        port, or, from outside the cluster, the address it arrived from and the port it reached."""
        namespace = (self._account / "namespace").read_text().strip()
        token = (self._account / "token").read_text().strip()
        # The token is read on every call: the kubelet rotates it in place.
        options = ({"transport": self._transport} if self._transport
                   else {"verify": ssl.create_default_context(cafile=str(self._account / "ca.crt"))})
        async with httpx.AsyncClient(base_url=API, headers={"Authorization": f"Bearer {token}"},
                                     timeout=5.0, **options) as client:
            targets: dict[str, asyncio.Task] = {}
            tiers: dict[tuple, asyncio.Task] = {}
            traces = asyncio.Semaphore(CONCURRENT_TRACES)

            def target(host):
                if host not in targets:
                    targets[host] = asyncio.ensure_future(self._target(client, namespace, host))
                return targets[host]

            def tier_of(policy):
                key = (policy.get("type"), policy.get("namespace"), policy.get("name"))
                if key not in tiers:
                    tiers[key] = asyncio.ensure_future(self._tier(client, policy))
                return tiers[key]

            async def one(flow):
                try:
                    if flow.get("address"):
                        return await self._admitted(client, flow)
                    return await self._decide(client, namespace, flow, target, tier_of, traces)
                except httpx.HTTPStatusError as e:
                    return {"error": f"{e.request.method} {e.request.url.path}: HTTP {e.response.status_code}"}
                except httpx.HTTPError as e:
                    return {"error": f"The Kubernetes API could not be reached: {e!r}"}
                except ValueError:
                    return {"point": "address to pod", "source_address": flow.get("address"),
                            "error": f"Not an IP address: {flow.get('address')}"}

            results = await asyncio.gather(*(one(f) for f in flows))
        return {flow["id"]: result for flow, result in zip(flows, results)}

    async def _decide(self, client, namespace, flow, target, tier_of, traces) -> dict:
        if not flow.get("pod"):
            return {"error": "No source pod given"}
        destination = await target(flow.get("host"))
        if "error" in destination:
            return {"source_pod": flow["pod"], **destination}
        decided = {"point": "pod to pod" if "pod" in destination else "pod to address",
                   "source_pod": flow["pod"],
                   **({"destination_pod": destination["pod"]} if "pod" in destination
                      else {"destination_address": destination["ip"]})}
        async with traces:
            status = await self._trace(client, namespace, flow["pod"], destination, flow.get("port"))
        if status.get("phase") != "Succeeded":
            return {**decided, "error": f"Traceflow {status.get('phase', 'unanswered')}: {status.get('reason', '')}".rstrip(": ")}
        steps = [o for r in status.get("results") or [] for o in r.get("observations") or []
                 if o.get("component") == "NetworkPolicy"]
        # A drop decides the flow wherever it happens; otherwise the first rule that let it on.
        step = next((o for o in steps if o.get("action") in ("Dropped", "Rejected")), steps[0] if steps else None)
        if step is None or not step.get("networkPolicy"):
            return {**decided, "layer": "none"} if step is None or step.get("action") == "Forwarded" \
                else {**decided, "layer": "isolated", "action": ACTIONS.get(step["action"], step["action"])}
        policy = policy_ref(step["networkPolicy"])
        tier = await tier_of(policy)
        action = ACTIONS.get(step.get("action"), step.get("action"))
        return {
            **decided,
            "layer": layer(tier, action),
            "tier": tier,
            "policy": policy["name"],
            "rule": step.get("networkPolicyRule") or None,
            "direction": "Out" if step.get("componentInfo", "").startswith("Egress") else "In",
            "action": action,
            "steps": [{"policy": o.get("networkPolicy"), "rule": o.get("networkPolicyRule"),
                       "table": o.get("componentInfo"), "action": o.get("action")} for o in steps],
        }

    async def _trace(self, client, namespace, pod, destination, port) -> dict:
        """One SYN of the flow, injected at the source pod's port; the Traceflow's status."""
        name = f"planespotter-{uuid.uuid4().hex[:16]}"
        response = await client.post(TRACEFLOWS, json={
            "apiVersion": "crd.antrea.io/v1beta1",
            "kind": "Traceflow",
            "metadata": {"name": name, "labels": {"app.kubernetes.io/part-of": "planespotter"}},
            "spec": {
                "source": {"namespace": namespace, "pod": pod},
                "destination": {"namespace": namespace, **destination} if "pod" in destination else destination,
                "packet": {"ipHeader": {"protocol": 6}, "transportHeader": {"tcp": {"dstPort": port, "flags": 2}}},
                "timeout": TRACE_SECONDS,
            },
        })
        response.raise_for_status()
        try:
            for _ in range(int(TRACE_SECONDS / max(self._poll, 0.1)) + 1):
                await asyncio.sleep(self._poll)
                response = await client.get(f"{TRACEFLOWS}/{name}")
                response.raise_for_status()
                status = response.json().get("status") or {}
                if status.get("phase") in ("Succeeded", "Failed"):
                    return status
            return {"phase": "Running", "reason": f"no result within {TRACE_SECONDS} s"}
        finally:
            await client.delete(f"{TRACEFLOWS}/{name}")

    async def _target(self, client, namespace, host) -> dict:
        """Where a flow's packet is traced to: a running pod behind a Service with a selector, the
        address behind one without, as in front of the database, or a name's address."""
        name = service_name(host, namespace)
        if name is not None:
            response = await client.get(f"/api/v1/namespaces/{namespace}/services/{name}")
            if response.status_code != 404:
                response.raise_for_status()
                selector = (response.json().get("spec") or {}).get("selector") or {}
                if selector:
                    response = await client.get(f"/api/v1/namespaces/{namespace}/pods", params={
                        "labelSelector": ",".join(f"{k}={v}" for k, v in sorted(selector.items())),
                        "fieldSelector": "status.phase=Running",
                    })
                    response.raise_for_status()
                    running = [p["metadata"]["name"] for p in response.json().get("items", [])
                               if not p["metadata"].get("deletionTimestamp")]
                    return {"pod": min(running)} if running else {
                        "point": "pod to pod", "error": f"No running pod behind the Service {host}"}
                response = await client.get(f"/apis/discovery.k8s.io/v1/namespaces/{namespace}/endpointslices",
                                            params={"labelSelector": f"kubernetes.io/service-name={name}"})
                response.raise_for_status()
                addresses = [a for s in response.json().get("items", []) for e in s.get("endpoints") or []
                             for a in e.get("addresses") or []]
                return {"ip": addresses[0]} if addresses else {
                    "point": "pod to address", "error": f"No address behind the Service {host}"}
        try:
            return {"ip": str(ipaddress.ip_address(host))}
        except ValueError:
            pass
        try:
            return {"ip": await self._resolve(host)}
        except OSError as e:
            return {"point": "pod to address", "error": f"{host} did not resolve: {e}"}

    async def _admitted(self, client, flow) -> dict:
        """The vDefend rule that lets an address outside the cluster in on a port, such as a load
        balancer's. A Traceflow starts at a pod, so the rules NSX pushed are read instead, for an
        ingress rule whose sources hold the address. No layer when none does."""
        address, port = ipaddress.ip_address(flow["address"]), flow.get("port")
        decided = {"point": "address to pod", "source_address": flow["address"]}
        response = await client.get(CLUSTER_POLICIES)
        response.raise_for_status()
        groups: dict[str, list] = {}
        pushed = [p for p in response.json().get("items", [])
                  if (p.get("spec") or {}).get("tier", "").startswith("nsx-category-")]
        for policy in sorted(pushed, key=lambda p: (p["spec"].get("priority", 0), p["metadata"]["name"])):
            for index, rule in enumerate(policy["spec"].get("ingress") or []):
                ports = [p.get("port") for p in rule.get("ports") or [] if p.get("port") is not None]
                if port is not None and ports and port not in ports:
                    continue
                cidrs = []
                for peer in rule.get("from") or []:
                    if (peer.get("ipBlock") or {}).get("cidr"):
                        cidrs.append(peer["ipBlock"]["cidr"])
                    if peer.get("group"):
                        cidrs += await self._group_cidrs(client, peer["group"], groups)
                if any(address in ipaddress.ip_network(c, strict=False) for c in cidrs):
                    return {**decided, "layer": "vdefend", "tier": policy["spec"]["tier"],
                            "policy": policy["metadata"]["name"], "rule": rule.get("name") or None,
                            "rule_index": index, "direction": "In", "action": rule.get("action")}
        return decided

    async def _group_cidrs(self, client, name, groups, depth=0) -> list:
        """The address blocks of a ClusterGroup and of the groups it holds."""
        if name in groups or depth > 3:
            return groups.get(name, [])
        groups[name] = []
        response = await client.get(CLUSTER_GROUPS.format(name=name))
        if response.status_code == 404:
            return []
        response.raise_for_status()
        spec = response.json().get("spec") or {}
        cidrs = [b["cidr"] for b in spec.get("ipBlocks") or [] if b.get("cidr")]
        if (spec.get("ipBlock") or {}).get("cidr"):
            cidrs.append(spec["ipBlock"]["cidr"])
        for child in spec.get("childGroups") or []:
            cidrs += await self._group_cidrs(client, child, groups, depth + 1)
        groups[name] = cidrs
        return cidrs

    @staticmethod
    async def _tier(client, policy) -> str | None:
        kind = policy.get("type")
        if kind == "K8sNetworkPolicy":
            return "kubernetes"
        path = POLICY_PATHS.get(kind)
        if path is None:
            return kind
        response = await client.get(path.format(namespace=policy.get("namespace"), name=policy.get("name")))
        response.raise_for_status()
        return (response.json().get("spec") or {}).get("tier") or "application"
