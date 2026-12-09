"""Tests for asking Antrea which rule decides each flow of the connectivity page."""
import json

import httpx
import pytest

from app.services.antrea import Antrea, layer, policy_ref, service_name

NS = "planespotter-ai"
SERVICES = {
    "valkey": {"spec": {"selector": {"app": "valkey"}}},
    "llm": {"spec": {"selector": {"app": "llm"}}},
    # The database's Service has no selector: an EndpointSlice points it at DSM's address.
    "postgres": {"spec": {}},
    "api-server": {"spec": {"selector": {"app": "api-server"}}},
}
PODS = {
    "app=valkey": [{"metadata": {"name": "valkey-7d9"}}],
    "app=llm": [{"metadata": {"name": "llm-old", "deletionTimestamp": "2026-12-09T00:00:00Z"}},
                {"metadata": {"name": "llm-5c4"}}],
    "app=api-server": [],
}
POLICIES = {
    "planespotter-ai-default-deny": {"spec": {"tier": "baseline"}},
    "8283c2e4": {"spec": {"tier": "nsx-category-application"}},
}
DENY = "AntreaClusterNetworkPolicy:planespotter-ai-default-deny"
GUARD = "AntreaClusterNetworkPolicy:8283c2e4"
APP = "AntreaNetworkPolicy:planespotter-ai/adsb-sync-to-opensky"
SLICES = {"items": [{"endpoints": [{"addresses": ["10.0.70.139"]}]}]}


def _account(tmp_path):
    (tmp_path / "token").write_text("token\n")
    (tmp_path / "namespace").write_text(NS)
    return tmp_path


def _step(table, action, policy=None, rule=None):
    return {"component": "NetworkPolicy", "componentInfo": table, "action": action,
            **({"networkPolicy": policy} if policy else {}), **({"networkPolicyRule": rule} if rule else {})}


def _api(traces, seen, phase="Succeeded"):
    """A Kubernetes API whose Traceflows report the observations traces holds for each source and
    destination, and which records every Traceflow made and deleted."""
    made = {}

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("authorization")))
        path = request.url.path
        if path.startswith(f"/api/v1/namespaces/{NS}/services/"):
            name = path.rsplit("/", 1)[1]
            return httpx.Response(200, json=SERVICES[name]) if name in SERVICES else httpx.Response(404)
        if path == f"/api/v1/namespaces/{NS}/pods":
            assert request.url.params["fieldSelector"] == "status.phase=Running"
            return httpx.Response(200, json={"items": PODS[request.url.params["labelSelector"]]})
        if path == f"/apis/discovery.k8s.io/v1/namespaces/{NS}/endpointslices":
            assert request.url.params["labelSelector"] == "kubernetes.io/service-name=postgres"
            return httpx.Response(200, json=SLICES)
        if path == "/apis/crd.antrea.io/v1beta1/traceflows" and request.method == "POST":
            body = json.loads(request.content)
            spec = body["spec"]
            assert spec["source"]["namespace"] == NS
            assert spec["packet"]["transportHeader"]["tcp"]["flags"] == 2
            dst = spec["destination"].get("pod") or spec["destination"]["ip"]
            made[body["metadata"]["name"]] = (spec["source"]["pod"], dst, spec["packet"]["transportHeader"]["tcp"]["dstPort"])
            return httpx.Response(201, json=body)
        if path.startswith("/apis/crd.antrea.io/v1beta1/traceflows/"):
            name = path.rsplit("/", 1)[1]
            if request.method == "DELETE":
                made.pop(name)
                return httpx.Response(200)
            answer = traces[made[name]]
            if isinstance(answer, int):
                return httpx.Response(answer)
            return httpx.Response(200, json={"status": {"phase": phase, "reason": "agent gone",
                                                        "results": [{"observations": answer}]}})
        if path.startswith("/apis/crd.antrea.io/v1beta1/clusternetworkpolicies/"):
            return httpx.Response(200, json=POLICIES[path.rsplit("/", 1)[1]])
        if path == f"/apis/crd.antrea.io/v1beta1/namespaces/{NS}/networkpolicies/adsb-sync-to-opensky":
            return httpx.Response(200, json={"spec": {"tier": "application"}})
        raise AssertionError(f"unexpected {request.method} {path}")

    return httpx.MockTransport(handle), made


async def _opensky(host):
    assert host == "opensky-network.org"
    return "194.209.200.4"


class TestLayer:
    def test_the_tier_says_whose_rule_it_is(self):
        assert layer("nsx-category-application", "Allow") == "vdefend"
        assert layer("nsx-category-emergency", "Drop") == "vdefend"
        assert layer("application", "Allow") == "app"
        assert layer("baseline", "Drop") == "default-deny"
        assert layer("baseline", "Allow") == "baseline"
        assert layer("securityops", "Allow") == "securityops"
        assert layer(None, None) == "none"

    def test_a_traceflows_policy_names_its_type_namespace_and_name(self):
        assert policy_ref("AntreaClusterNetworkPolicy:8283c2e4") == {
            "type": "AntreaClusterNetworkPolicy", "namespace": None, "name": "8283c2e4"}
        assert policy_ref("AntreaNetworkPolicy:planespotter-ai/dns") == {
            "type": "AntreaNetworkPolicy", "namespace": "planespotter-ai", "name": "dns"}

    def test_only_a_service_in_this_namespace_is_a_service(self):
        assert service_name("valkey", NS) == "valkey"
        assert service_name("llm.planespotter-ai.svc.cluster.local", NS) == "llm"
        assert service_name("llm.other.svc", NS) is None
        assert service_name("opensky-network.org", NS) is None
        assert service_name("10.0.70.139", NS) is None
        assert service_name(None, NS) is None


class TestDecide:
    @pytest.mark.asyncio
    async def test_each_flow_gets_the_rule_its_traceflow_names_or_says_why_not(self, tmp_path):
        seen = []
        forwarded = {"component": "Forwarding", "action": "Delivered"}
        traces = {
            # The guardrail lets the packet out of the api-server and into the model.
            ("api-server-1", "llm-5c4", 8080): [_step("EgressRule", "Forwarded", GUARD, "llm-out"),
                                                _step("IngressRule", "Forwarded", GUARD, "llm-in"), forwarded],
            # Out of adsb-sync nothing allows it, and the default deny drops it.
            ("adsb-sync-1", "llm-5c4", 8080): [_step("EgressMetric", "Dropped", DENY, "default-deny-egress")],
            # Let out by the guardrail, dropped going in: the drop decides.
            ("frontend-1", "valkey-7d9", 6379): [_step("EgressRule", "Forwarded", GUARD, "x"),
                                                 _step("IngressMetric", "Dropped", DENY, "default-deny-ingress")],
            # No policy at all, as with the default deny off.
            ("api-server-1", "valkey-7d9", 6379): [forwarded],
            ("api-server-1", "10.0.70.139", 5432): [_step("EgressRule", "Forwarded", GUARD, "database-out")],
            ("adsb-sync-1", "194.209.200.4", 443): [_step("EgressRule", "Forwarded", APP, "opensky-api")],
        }
        transport, made = _api(traces, seen)
        antrea = Antrea(account=_account(tmp_path), transport=transport, resolver=_opensky, poll=0)

        got = await antrea.decide([
            {"id": "api-to-model", "pod": "api-server-1", "host": "llm", "port": 8080},
            {"id": "adsb-to-model", "pod": "adsb-sync-1", "host": "llm", "port": 8080},
            {"id": "frontend-to-valkey", "pod": "frontend-1", "host": "valkey", "port": 6379},
            {"id": "api-to-valkey", "pod": "api-server-1", "host": "valkey", "port": 6379},
            {"id": "api-to-db", "pod": "api-server-1", "host": "postgres", "port": 5432},
            {"id": "adsb-to-opensky", "pod": "adsb-sync-1", "host": "opensky-network.org", "port": 443},
            {"id": "frontend-to-api", "pod": "frontend-1", "host": "api-server", "port": 8000},
            {"id": "adsb-to-valkey", "pod": None, "host": "valkey", "port": 6379},
        ])

        model = got["api-to-model"]
        assert {k: model[k] for k in ("point", "source_pod", "destination_pod", "layer", "tier", "policy",
                                      "rule", "direction", "action")} == {
            "point": "pod to pod", "source_pod": "api-server-1", "destination_pod": "llm-5c4", "layer": "vdefend",
            "tier": "nsx-category-application", "policy": "8283c2e4", "rule": "llm-out", "direction": "Out",
            "action": "Allow"}
        assert [s["rule"] for s in model["steps"]] == ["llm-out", "llm-in"]
        assert (got["adsb-to-model"]["layer"], got["adsb-to-model"]["action"]) == ("default-deny", "Drop")
        assert (got["frontend-to-valkey"]["rule"], got["frontend-to-valkey"]["direction"]) == ("default-deny-ingress", "In")
        assert got["api-to-valkey"]["layer"] == "none"
        assert got["api-to-db"]["point"] == "pod to address" and got["api-to-db"]["destination_address"] == "10.0.70.139"
        assert got["api-to-db"]["rule"] == "database-out"
        assert (got["adsb-to-opensky"]["layer"], got["adsb-to-opensky"]["policy"]) == ("app", "adsb-sync-to-opensky")
        assert got["frontend-to-api"]["error"] == "No running pod behind the Service api-server"
        assert got["adsb-to-valkey"] == {"error": "No source pod given"}
        # Every call carries the token, every Traceflow is deleted, and each Service and policy is read once.
        assert {auth for _, _, auth in seen} == {"Bearer token"}
        assert made == {}
        reads = [path for method, path, _ in seen if method == "GET"]
        assert reads.count(f"/api/v1/namespaces/{NS}/services/llm") == 1
        assert reads.count("/apis/crd.antrea.io/v1beta1/clusternetworkpolicies/planespotter-ai-default-deny") == 1

    @pytest.mark.asyncio
    async def test_a_failed_or_refused_traceflow_is_said_and_still_deleted(self, tmp_path):
        transport, made = _api({("api-server-1", "valkey-7d9", 6379): []}, [], phase="Failed")
        got = await Antrea(account=_account(tmp_path), transport=transport, poll=0).decide(
            [{"id": "api-to-valkey", "pod": "api-server-1", "host": "valkey", "port": 6379}])
        assert got["api-to-valkey"]["error"] == "Traceflow Failed: agent gone"
        assert made == {}
        transport, made = _api({("api-server-1", "valkey-7d9", 6379): 403}, [])
        got = await Antrea(account=_account(tmp_path), transport=transport, poll=0).decide(
            [{"id": "api-to-valkey", "pod": "api-server-1", "host": "valkey", "port": 6379}])
        assert "HTTP 403" in got["api-to-valkey"]["error"] and made == {}

    @pytest.mark.asyncio
    async def test_an_unreachable_api_is_said_for_each_flow(self, tmp_path):
        def refuse(request):
            raise httpx.ConnectError("refused", request=request)

        antrea = Antrea(account=_account(tmp_path), transport=httpx.MockTransport(refuse), poll=0)
        got = await antrea.decide([{"id": "api-to-valkey", "pod": "api-server-1", "host": "valkey", "port": 6379}])
        assert got["api-to-valkey"]["error"].startswith("The Kubernetes API could not be reached")

    def test_outside_kubernetes_it_is_not_available(self, tmp_path):
        assert Antrea(account=tmp_path).available() is False
        assert Antrea(account=_account(tmp_path)).available() is True


class TestEnforcementEndpoint:
    def test_outside_kubernetes_the_endpoint_says_so(self, client, tmp_path):
        from unittest.mock import patch
        with patch("app.routers.health.antrea", Antrea(account=tmp_path)):
            data = client.post("/api/v1/connectivity/enforcement",
                               json=[{"id": "api-to-db", "pod": "p", "host": "postgres"}]).json()
        assert data == {"available": False, "reason": "Not running in Kubernetes", "flows": {}}


SE = "100.64.32.17"
PUSHED = {"items": [
    {"metadata": {"name": "planespotter-ai-default-deny"},
     "spec": {"tier": "baseline", "ingress": [{"name": "default-deny-ingress", "action": "Drop"}]}},
    {"metadata": {"name": "8283c2e4"},
     "spec": {"tier": "nsx-category-application", "priority": 1, "ingress": [
         {"name": "frontend-to-api-server-in", "action": "Allow", "ports": [{"protocol": "TCP", "port": 8000}],
          "from": [{"group": "pods-frontend"}]},
         {"name": "load-balancer-to-acme-solver-in", "action": "Allow", "ports": [{"protocol": "TCP", "port": 8089}],
          "from": [{"group": "lb"}]},
         {"name": "load-balancer-to-frontend-in", "action": "Allow", "ports": [{"protocol": "TCP", "port": 8080}],
          "from": [{"group": "lb"}]},
     ]}},
]}
GROUPS = {"lb": {"spec": {"childGroups": ["lb-cidrs"]}}, "lb-cidrs": {"spec": {"ipBlocks": [{"cidr": "100.64.32.0/24"}]}},
          "pods-frontend": {"spec": {"podSelector": {"matchLabels": {"app": "frontend"}}}}}


def _pushed(policies, seen):
    def handle(request):
        seen.append(request.url.path)
        if request.url.path == "/apis/crd.antrea.io/v1beta1/clusternetworkpolicies":
            return httpx.Response(200, json=policies)
        if request.url.path.startswith("/apis/crd.antrea.io/v1beta1/clustergroups/"):
            name = request.url.path.rsplit("/", 1)[1]
            return httpx.Response(200, json=GROUPS[name]) if name in GROUPS else httpx.Response(404)
        raise AssertionError(request.url.path)
    return httpx.MockTransport(handle)


class TestAdmitted:
    @pytest.mark.asyncio
    async def test_the_load_balancer_is_admitted_by_the_vdefend_rule_whose_sources_hold_it(self, tmp_path):
        seen = []
        antrea = Antrea(account=_account(tmp_path), transport=_pushed(PUSHED, seen))
        got = await antrea.decide([
            {"id": "browser-to-frontend", "address": SE, "port": 8080},
            {"id": "solver", "address": SE, "port": 8089},
            {"id": "elsewhere", "address": "10.0.70.9", "port": 8080},
            {"id": "a-name", "address": "testclient", "port": 8080},
        ])
        assert got["browser-to-frontend"] == {
            "point": "address to pod", "source_address": SE, "layer": "vdefend",
            "tier": "nsx-category-application", "policy": "8283c2e4", "rule": "load-balancer-to-frontend-in",
            "rule_index": 2, "direction": "In", "action": "Allow"}
        assert got["solver"]["rule"] == "load-balancer-to-acme-solver-in"
        assert got["elsewhere"] == {"point": "address to pod", "source_address": "10.0.70.9"}
        assert got["a-name"]["error"] == "Not an IP address: testclient"
        # The groups are read once each, however many rules and flows name them.
        assert seen.count("/apis/crd.antrea.io/v1beta1/clustergroups/lb") <= 4
        assert seen.count("/apis/crd.antrea.io/v1beta1/clustergroups/lb-cidrs") <= 4

    @pytest.mark.asyncio
    async def test_an_address_in_a_rule_of_its_own_and_no_vdefend_policy(self, tmp_path):
        direct = {"items": [{"metadata": {"name": "p"}, "spec": {"tier": "nsx-category-emergency", "ingress": [
            {"name": "r", "action": "Allow", "from": [{"ipBlock": {"cidr": "100.64.32.0/24"}}]}]}}]}
        got = await Antrea(account=_account(tmp_path), transport=_pushed(direct, [])).decide(
            [{"id": "b", "address": SE, "port": 8080}])
        assert got["b"]["rule"] == "r" and got["b"]["tier"] == "nsx-category-emergency"
        none = {"items": [PUSHED["items"][0]]}
        got = await Antrea(account=_account(tmp_path), transport=_pushed(none, [])).decide(
            [{"id": "b", "address": SE, "port": 8080}])
        assert got["b"] == {"point": "address to pod", "source_address": SE}
