"""Tests for the database connection's TLS setting."""
import ssl

import certifi

from app.database import ssl_setting


class TestSslSetting:
    """Tests for ssl_setting."""

    def test_plain_without_a_ca_certificate(self):
        """Test no CA certificate means a plain connection, as docker-compose's Postgres needs."""
        assert ssl_setting(None) is False

    def test_verify_full_with_a_ca_certificate(self):
        """Test a CA certificate means TLS that checks the server's certificate and its name."""
        context = ssl_setting(certifi.where())

        assert isinstance(context, ssl.SSLContext)
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname is True

    def test_verify_ca_checks_the_certificate_but_not_its_name(self):
        """Test verify-ca, for a client that connects by an address the certificate does not name."""
        context = ssl_setting(certifi.where(), "verify-ca")

        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname is False
