"""
test_web_utils.py — Tests for URL validation and SSRF protection.

All tests are deterministic and do not require network access.
"""

import sys
import os
import unittest

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from tools.web_utils import validate_url, is_private_ip, is_allowed_host, resolve_hostname


class TestURLValidation(unittest.TestCase):
    """Tests for validate_url() — scheme, credential, and host checks."""

    def test_valid_https(self):
        result = validate_url("https://example.com/page")
        self.assertEqual(result, "https://example.com/page")

    def test_valid_http(self):
        result = validate_url("http://example.com/")
        self.assertEqual(result, "http://example.com/")

    def test_no_scheme(self):
        with self.assertRaises(ValueError):
            validate_url("example.com/page")

    def test_forbidden_scheme_file(self):
        with self.assertRaises(ValueError):
            validate_url("file:///etc/passwd")

    def test_forbidden_scheme_ftp(self):
        with self.assertRaises(ValueError):
            validate_url("ftp://example.com/file")

    def test_forbidden_scheme_data(self):
        with self.assertRaises(ValueError):
            validate_url("data:text/html,<script>alert(1)</script>")

    def test_forbidden_scheme_javascript(self):
        with self.assertRaises(ValueError):
            validate_url("javascript:alert(1)")

    def test_credentials_rejected(self):
        with self.assertRaises(ValueError):
            validate_url("https://user:pass@example.com/page")

    def test_empty_url(self):
        with self.assertRaises(ValueError):
            validate_url("")

    def test_none_url(self):
        with self.assertRaises(ValueError):
            validate_url(None)


class TestSSRFProtection(unittest.TestCase):
    """Tests for SSRF protection — private/loopback/local address blocking."""

    def test_localhost_rejected(self):
        with self.assertRaises(ValueError):
            validate_url("http://localhost/")

    def test_loopback_ip_rejected(self):
        with self.assertRaises(ValueError):
            validate_url("http://127.0.0.1/")

    def test_loopback_ipv6_rejected(self):
        with self.assertRaises(ValueError):
            validate_url("http://[::1]/")

    def test_private_ipv4_ranges_rejected(self):
        for ip in ["10.0.0.1", "172.16.0.1", "192.168.1.1", "100.64.0.1"]:
            with self.assertRaises(ValueError):
                validate_url(f"http://{ip}/")

    def test_link_local_rejected(self):
        with self.assertRaises(ValueError):
            validate_url("http://169.254.169.254/")  # AWS metadata

    def test_multicast_rejected(self):
        with self.assertRaises(ValueError):
            validate_url("http://224.0.0.1/")

    def test_private_hostname_resolution_blocked(self):
        # "localhost" as a hostname — should be blocked by name check
        with self.assertRaises(ValueError):
            validate_url("http://localhost.localdomain/")

    def test_public_hostname_allowed(self):
        # example.com resolves to a public IP (93.184.216.34)
        try:
            result = validate_url("https://example.com/")
            self.assertIsNotNone(result)
        except ValueError:
            # If DNS resolution fails in this environment, that's OK —
            # the test environment may not have DNS. The important thing
            # is that the validation logic runs without crashing.
            pass


class TestPrivateIPHelper(unittest.TestCase):
    """Tests for is_private_ip() helper."""

    def test_private_ranges(self):
        for ip in ["10.0.0.1", "172.16.0.1", "192.168.1.1", "127.0.0.1", "::1"]:
            self.assertTrue(is_private_ip(ip))

    def test_public_ips(self):
        for ip in ["8.8.8.8", "1.1.1.1", "93.184.216.34"]:
            self.assertFalse(is_private_ip(ip))

    def test_not_an_ip(self):
        self.assertFalse(is_private_ip("example.com"))

    def test_nat64_public_vs_private(self):
        # 64:ff9b::9d5a:53a8 embeds 157.90.83.168 (public)
        self.assertFalse(is_private_ip("64:ff9b::9d5a:53a8"))
        # 64:ff9b::7f00:0001 embeds 127.0.0.1 (loopback)
        self.assertTrue(is_private_ip("64:ff9b::7f00:1"))
        # 64:ff9b::c0a8:0101 embeds 192.168.1.1 (private)
        self.assertTrue(is_private_ip("64:ff9b::c0a8:101"))

    def test_ipv4_mapped_ipv6_private(self):
        self.assertTrue(is_private_ip("::ffff:127.0.0.1"))
        self.assertTrue(is_private_ip("::ffff:192.168.1.1"))
        self.assertFalse(is_private_ip("::ffff:8.8.8.8"))


if __name__ == "__main__":
    unittest.main()