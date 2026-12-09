"""Tests for frontend page routes."""
import json
import pytest
from unittest.mock import patch, AsyncMock


class TestHealthzEndpoint:
    """Tests for healthz endpoint."""

    def test_healthz_returns_ok(self, client):
        """Test healthz endpoint returns ok status."""
        response = client.get("/healthz")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"


class TestIndexPage:
    """Tests for index page."""

    def test_index_returns_html(self, client):
        """Test index page returns HTML."""
        response = client.get("/")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]


class TestSearchPage:
    """Tests for search page."""

    def test_search_page_without_query(self, client, mock_api_client):
        """Test search page renders without search query."""
        with patch("app.routers.pages.api_client", mock_api_client):
            response = client.get("/search")

        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        # API should not be called without search params
        mock_api_client.search_aircraft.assert_not_called()

    def test_search_page_with_manufacturer_filter(
        self, client, mock_api_client, sample_search_results
    ):
        """Test search page with manufacturer filter."""
        mock_api_client.search_aircraft.return_value = sample_search_results

        with patch("app.routers.pages.api_client", mock_api_client):
            response = client.get("/search?manufacturer=Boeing")

        assert response.status_code == 200
        mock_api_client.search_aircraft.assert_called_once()
        call_kwargs = mock_api_client.search_aircraft.call_args[1]
        assert call_kwargs["manufacturer"] == "Boeing"

    def test_search_page_with_status_filter(
        self, client, mock_api_client, sample_search_results
    ):
        """Test search page with airborne status filter."""
        mock_api_client.search_aircraft.return_value = sample_search_results

        with patch("app.routers.pages.api_client", mock_api_client):
            response = client.get("/search?status=airborne")

        assert response.status_code == 200
        mock_api_client.search_aircraft.assert_called_once()
        call_kwargs = mock_api_client.search_aircraft.call_args[1]
        assert call_kwargs["status"] == "airborne"

    def test_search_page_with_pagination(
        self, client, mock_api_client, sample_search_results
    ):
        """Test search page with pagination."""
        mock_api_client.search_aircraft.return_value = sample_search_results

        with patch("app.routers.pages.api_client", mock_api_client):
            response = client.get("/search?manufacturer=Boeing&page=2")

        assert response.status_code == 200
        call_kwargs = mock_api_client.search_aircraft.call_args[1]
        assert call_kwargs["page"] == 2

    def test_search_page_api_error(self, client, mock_api_client):
        """Test search page handles API errors gracefully."""
        mock_api_client.search_aircraft.side_effect = Exception("Connection failed")

        with patch("app.routers.pages.api_client", mock_api_client):
            response = client.get("/search?manufacturer=Boeing")

        assert response.status_code == 200
        # Page should still render with error message


class TestAircraftDetailPage:
    """Tests for aircraft detail page."""

    def test_aircraft_detail_found(
        self, client, mock_api_client, sample_aircraft_data
    ):
        """Test aircraft detail page when aircraft found."""
        mock_api_client.get_aircraft.return_value = sample_aircraft_data

        with patch("app.routers.pages.api_client", mock_api_client):
            response = client.get("/aircraft/abc123")

        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        mock_api_client.get_aircraft.assert_called_once_with("abc123")

    def test_aircraft_detail_not_found(self, client, mock_api_client):
        """Test aircraft detail page when aircraft not found."""
        mock_api_client.get_aircraft.return_value = None

        with patch("app.routers.pages.api_client", mock_api_client):
            response = client.get("/aircraft/nonexistent")

        assert response.status_code == 200
        # Page renders but shows error message

    def test_aircraft_detail_api_error(self, client, mock_api_client):
        """Test aircraft detail page handles API errors."""
        mock_api_client.get_aircraft.side_effect = Exception("Connection failed")

        with patch("app.routers.pages.api_client", mock_api_client):
            response = client.get("/aircraft/abc123")

        assert response.status_code == 200
        # Page should still render with error message


class TestHealthPage:
    """Tests for health dashboard page."""

    def test_health_page_with_data(self, client, mock_api_client, sample_health_data):
        """Test health page renders with health data."""
        mock_api_client.get_health.return_value = sample_health_data

        with patch("app.routers.pages.api_client", mock_api_client):
            response = client.get("/health")

        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]

    def test_health_page_no_data(self, client, mock_api_client):
        """Test health page renders when API returns None."""
        mock_api_client.get_health.return_value = None

        with patch("app.routers.pages.api_client", mock_api_client):
            response = client.get("/health")

        assert response.status_code == 200

    def test_health_page_uses_default_grafana_url(self, client, mock_api_client, sample_health_data):
        """Test health page renders Grafana iframes with default URL."""
        mock_api_client.get_health.return_value = sample_health_data

        with patch("app.routers.pages.api_client", mock_api_client):
            response = client.get("/health")

        assert response.status_code == 200
        html = response.text
        assert "http://localhost:3000/d/http-traffic" in html
        assert "http://localhost:3000/d/data-stores" in html
        assert "http://localhost:3000/d/container-metrics" in html
        assert "http://localhost:3000/d/planespotter-logs" in html

    def test_health_page_uses_custom_grafana_url(self, mock_api_client, sample_health_data):
        """Test health page renders Grafana iframes with custom URL."""
        mock_api_client.get_health.return_value = sample_health_data

        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.settings") as mock_settings:
            mock_settings.grafana_url = "/grafana"
            mock_settings.vcf_operations_url = None
            mock_settings.llm_label = None
            from fastapi.testclient import TestClient
            from app.main import app
            with TestClient(app) as test_client:
                response = test_client.get("/health")

        assert response.status_code == 200
        html = response.text
        assert "/grafana/d/http-traffic" in html
        assert "/grafana/d/data-stores" in html
        assert "/grafana/d/container-metrics" in html
        assert "/grafana/d/planespotter-logs" in html
        # JS variable should also use custom URL
        assert "var GRAFANA_URL = '/grafana'" in html


def _row(id, source, destination, policy, status):
    return {"id": id, "source": source, "destination": destination, "port": 5432,
            "protocol": "TCP", "policy": policy, "status": status, "latency_ms": 1.0,
            "error": None if status == "connected" else "Connection timed out"}


class TestConnectivityPage:
    """Tests for connectivity page."""

    def test_connectivity_page_with_data(
        self, client, mock_api_client, sample_connectivity_data
    ):
        """Test connectivity page renders with data."""
        mock_api_client.get_connectivity.return_value = sample_connectivity_data

        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.frontend_probes", AsyncMock(return_value=[])):
            response = client.get("/connectivity")

        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "4 of 4 as intended" in response.text

    def test_connectivity_page_no_data(self, client, mock_api_client):
        """Test the frontend's own rows still render, with a warning, when the API is unreachable."""
        mock_api_client.get_connectivity.return_value = None
        own = [_row("frontend-to-api", "Frontend", "API Server", "allow", "blocked")]

        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.frontend_probes", AsyncMock(return_value=own)):
            response = client.get("/connectivity")

        assert response.status_code == 200
        assert "The API server could not be reached" in response.text
        assert "Broken" in response.text

    def test_each_flow_is_judged_against_its_policy(self, client, mock_api_client):
        """Test the verdicts: allowed and connected, denied and blocked, denied but open, allowed but blocked."""
        mock_api_client.get_connectivity.return_value = {
            "timestamp": "2026-11-24T00:00:00Z",
            "summary": {},
            "connections": [
                _row("api-to-db", "API Server", "PostgreSQL", "allow", "connected"),
                _row("adsb-to-db", "ADSB-Sync", "PostgreSQL", "deny", "blocked"),
                _row("adsb-to-model", "ADSB-Sync", "Language model", "deny", "connected"),
                _row("api-to-model", "API Server", "Language model", "allow", "blocked"),
            ],
        }

        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.frontend_probes", AsyncMock(return_value=[])):
            response = client.get("/connectivity")

        assert "2 of 4 as intended" in response.text
        assert "1 Broken" in response.text
        assert "1 Not enforced" in response.text
        assert "Allowed flows are blocked: the app is broken" in response.text

    def test_each_flow_shows_the_rule_antrea_says_decides_it(self, client, mock_api_client):
        """Test a vDefend guardrail, the default deny, a flow to an address and a refusal each show."""
        mock_api_client.get_connectivity.return_value = {
            "timestamp": "2026-12-09T00:00:00Z",
            "summary": {},
            "connections": [
                _row("api-to-model", "API Server", "Language model", "allow", "connected"),
                _row("adsb-to-model", "ADSB-Sync", "Language model", "deny", "blocked"),
                _row("api-to-db", "API Server", "PostgreSQL", "allow", "connected"),
                _row("api-to-valkey", "API Server", "Valkey", "allow", "connected"),
            ],
        }
        mock_api_client.get_enforcement.return_value = {"available": True, "flows": {
            "api-to-model": {"point": "pod to pod", "layer": "vdefend", "tier": "nsx-category-application",
                             "policy": "a1b2c3", "rule": "llm-out", "rule_index": 0, "action": "Allow"},
            "adsb-to-model": {"point": "pod to pod", "layer": "default-deny", "tier": "baseline",
                              "policy": "planespotter-ai-default-deny", "rule": "default-deny-egress",
                              "rule_index": 0, "action": "Drop"},
            "api-to-db": {"point": "pod to address", "layer": "vdefend", "tier": "nsx-category-application",
                          "policy": "a1b2c3", "rule": "database-out", "action": "Allow"},
            "api-to-valkey": {"error": "POST /apis/controlplane.antrea.io/v1beta2/networkpolicyevaluation: HTTP 403"},
        }}

        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.frontend_probes", AsyncMock(return_value=[])):
            html = client.get("/connectivity").text

        assert "<code>llm-out</code>" in html
        assert "Allow, nsx-category-application" in html
        assert "Default deny: <code>planespotter-ai-default-deny</code>, Drop" in html
        assert "Antrea, pod to address" in html and "<code>database-out</code>" in html
        assert "HTTP 403" in html
        # The map draws the denied flow dashed and grey once blocked, badged by its layer.
        assert 'stroke="var(--ps-text-muted)" stroke-width="1.5" stroke-dasharray="5 4"' in html
        assert "ADSB-Sync → Language model: denied, blocked. Antrea, pod to pod: Default deny default-deny-egress (Drop)" in html
        assert ">V</text>" in html and ">D</text>" in html
        sent = mock_api_client.get_enforcement.call_args.args[0]
        assert [c["id"] for c in sent] == ["api-to-model", "adsb-to-model", "api-to-db", "api-to-valkey",
                                           "browser-to-frontend"]

    def test_the_load_balancer_is_drawn_with_the_vdefend_rule_that_admits_it(self, client, mock_api_client):
        """Test Avi sits between the browser and the frontend, with the rule NSX pushed for it."""
        mock_api_client.get_connectivity.return_value = {
            "timestamp": "2026-12-09T00:00:00Z", "summary": {},
            "connections": [_row("adsb-to-db", "ADSB-Sync", "PostgreSQL", "deny", "connected")],
        }
        mock_api_client.get_enforcement.return_value = {"available": True, "flows": {
            "browser-to-frontend": {"point": "address to pod", "source_address": "100.64.32.17", "layer": "vdefend",
                                    "tier": "nsx-category-application", "policy": "8283c2e4",
                                    "rule": "load-balancer-to-frontend-in", "rule_index": 2, "action": "Allow"}}}
        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.settings.ingress_path", "Gateway|Lab router,NSX Edge|Tier-0,Avi|Service Engine"), \
             patch("app.routers.pages.settings.llm_label", "llama.cpp, in the cluster"), \
             patch("app.routers.pages.frontend_probes", AsyncMock(return_value=[])):
            html = client.get("/connectivity").text

        assert 'viewBox="0 0 1088 340"' in html and '<g transform="translate(268,0)">' in html
        assert ">NSX Edge</text>" in html and ">Tier-0</text>" in html and ">Avi</text>" in html
        assert "Your browser, through Gateway, NSX Edge, Avi" in html
        assert "<code>load-balancer-to-frontend-in</code>" in html
        assert "Antrea, address to pod: vDefend guardrail load-balancer-to-frontend-in (Allow)" in html
        assert ">llama.cpp, in the cluster</text>" in html and "OpenAI API" not in html
        # A denied flow that connects is amber and dashed.
        assert 'stroke="var(--ps-amber)" stroke-width="1.5" stroke-dasharray="5 4"' in html
        sent = mock_api_client.get_enforcement.call_args.args[0]
        assert sent[-1] == {"id": "browser-to-frontend", "address": "testclient", "port": 80}

    def test_the_edge_hop_shows_the_gateway_firewall_rules_the_platform_wrote(self, client, mock_api_client, tmp_path):
        """Test the NSX Edge hop carries the rules written for the app's address, and the table names them."""
        rules = tmp_path / "rules.json"
        rules.write_text(json.dumps({
            "hop": "NSX Edge", "firewall": "vDefend gateway firewall", "addresses": ["10.0.70.140"],
            "rules": [{"id": "planespotter-web-in", "action": "ALLOW", "services": ["HTTP", "HTTPS"]},
                      {"id": "planespotter-other-in", "action": "DROP", "services": ["ANY"]}]}))
        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.settings.ingress_path", "Gateway|Lab router,NSX Edge|Tier-0 and VPC,Avi|Service Engine"), \
             patch("app.routers.pages.settings.edge_firewall_file", str(rules)), \
             patch("app.routers.pages.frontend_probes", AsyncMock(return_value=[])):
            html = client.get("/connectivity", headers={"X-Forwarded-Proto": "https"}).text
        assert ("<title>vDefend gateway firewall on NSX Edge, for 10.0.70.140: planespotter-web-in (Allow HTTP, HTTPS); "
                "planespotter-other-in (Drop ANY)</title>") in html
        assert '<circle cx="324" cy="30" r="8"' in html
        assert "Avi, through NSX Edge" in html and "<code>443</code>" in html
        assert "<code>planespotter-web-in</code>" in html and "<code>planespotter-other-in</code>" in html
        assert "For 10.0.70.140" in html
        assert "on NSX Edge marks the vDefend gateway firewall rules it holds for the app's address" in html

    def test_a_hop_shows_no_rules_without_a_file_or_with_one_for_another_hop(self, client, mock_api_client, tmp_path):
        """Test a missing file, one for a hop not on the path, and an unreadable one leave the map as it was."""
        other = tmp_path / "other.json"
        other.write_text(json.dumps({"hop": "Somewhere", "firewall": "f", "rules": []}))
        broken = tmp_path / "broken.json"
        broken.write_text("{not json")
        for path in [str(tmp_path / "absent.json"), str(other), str(broken), None]:
            with patch("app.routers.pages.api_client", mock_api_client), \
                 patch("app.routers.pages.settings.ingress_path", "Gateway|Lab router,NSX Edge|Tier-0 and VPC,Avi|Service Engine"), \
                 patch("app.routers.pages.settings.edge_firewall_file", path), \
                 patch("app.routers.pages.frontend_probes", AsyncMock(return_value=[])):
                html = client.get("/connectivity").text
            assert "gateway firewall" not in html and 'cy="30" r="8"' not in html, path
            assert "Your browser, through Gateway, NSX Edge, Avi" in html, path

    def test_without_a_load_balancer_the_browser_reaches_the_frontend(self, client, mock_api_client):
        """Test outside the lab the map has no load balancer and the model a generic name."""
        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.frontend_probes", AsyncMock(return_value=[])):
            html = client.get("/connectivity").text
        assert 'viewBox="0 0 820 340"' in html and "Service Engine</text>" not in html
        assert ">Self-hosted model</text>" in html

    def test_the_page_says_when_antrea_was_not_asked(self, client, mock_api_client):
        """Test outside Kubernetes the page says why no rule is named, and when the API cannot say."""
        mock_api_client.get_connectivity.return_value = {
            "timestamp": "2026-12-09T00:00:00Z", "summary": {},
            "connections": [_row("api-to-db", "API Server", "PostgreSQL", "allow", "connected")],
        }
        mock_api_client.get_enforcement.return_value = {
            "available": False, "reason": "Not running in Kubernetes", "flows": {}}
        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.frontend_probes", AsyncMock(return_value=[])):
            html = client.get("/connectivity").text
        assert "Antrea was not asked which rules decide the flows: Not running in Kubernetes." in html

        mock_api_client.get_enforcement.return_value = None
        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.frontend_probes", AsyncMock(return_value=[])):
            html = client.get("/connectivity").text
        assert "The API server could not say which rules decide the flows." in html

    def test_the_request_shows_how_it_arrived(self, client, mock_api_client):
        """Test the page shows the forwarded headers a load balancer or ingress added."""
        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.frontend_probes", AsyncMock(return_value=[])):
            response = client.get("/connectivity", headers={
                "X-Forwarded-For": "10.0.70.9", "X-Forwarded-Proto": "https"})

        assert "X-Forwarded-For <code>10.0.70.9</code>" in response.text
        assert "X-Forwarded-Proto <code>https</code>" in response.text


class TestObservabilityPage:
    """The observability page: Grafana beside docker-compose, VCF Operations on VCF."""

    AI = {"model": "qwen3-4b", "features": {
        "ask": {"answers": 3, "answer_seconds": 4.25, "first_words_seconds": None, "prompt_tokens": 2400,
                "completion_tokens": 150, "tokens_per_second": 11.76},
        "story": {"answers": 1, "answer_seconds": 20.0, "first_words_seconds": 1.5, "prompt_tokens": 600,
                  "completion_tokens": 240, "tokens_per_second": 12.0}}}

    def test_on_vcf_it_links_to_vcf_operations_in_place_of_grafana(self, client, mock_api_client):
        """Test with VCF Operations named the Grafana panels and stack go, and the model's numbers show."""
        mock_api_client.get_health.return_value = {"timestamp": "t", "status": "healthy", "services": [
            {"name": "grafana", "status": "unhealthy", "critical": False, "description": "dashboards"}]}
        mock_api_client.get_ai_stats.return_value = self.AI
        with patch("app.routers.pages.api_client", mock_api_client), \
             patch("app.routers.pages.settings.vcf_operations_url", "https://vcf-ops.lab/"), \
             patch("app.routers.pages.settings.llm_label", "llama.cpp, in the cluster"):
            html = client.get("/health").text
        assert 'href="https://vcf-ops.lab/"' in html and "Open VCF Operations" in html
        assert "<iframe" not in html and ">Observability Stack</h2>" not in html
        assert "llama.cpp, in the cluster, as the API server has measured it" in html
        assert "<td>Ask Planespotter</td>" in html and "4.2 s" in html and "1.5 s" in html and "11.8" in html

    def test_beside_docker_compose_grafana_stays(self, client, mock_api_client):
        """Test without VCF Operations the Grafana panels stay, with the model's numbers above them."""
        mock_api_client.get_ai_stats.return_value = self.AI
        with patch("app.routers.pages.api_client", mock_api_client):
            html = client.get("/health").text
        assert "<iframe" in html and "Open VCF Operations" not in html
        assert "<td>Aircraft stories</td>" in html

