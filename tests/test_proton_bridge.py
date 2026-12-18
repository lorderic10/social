"""Local Proton Mail Bridge and alias handling without a running mail server."""
import ssl
import unittest
from unittest.mock import Mock, call, patch

from social.app.channels.integrations import IntegrationError, _mail_body, fetch_inbox


class ProtonBridgeTests(unittest.TestCase):
    def setUp(self):
        self.record = {
            "provider": "proton", "imap_host": "127.0.0.1", "imap_port": 1143,
            "imap_username": "main@example.org", "imap_password": "bridge-password",
            "imap_ca_file": "local-ca.pem",
        }
        self.connection = Mock()
        self.connection.starttls.return_value = ("OK", [])
        self.connection.select.return_value = ("OK", [])
        self.connection.uid.return_value = ("OK", [b""])
        self.context = self.enterContext(patch("ssl.create_default_context"))
        self.starttls = self.enterContext(patch("imaplib.IMAP4", return_value=self.connection))
        self.implicit_tls = self.enterContext(patch("imaplib.IMAP4_SSL", return_value=self.connection))

    def test_requires_starttls_with_configured_certificate_before_login(self):
        self.assertEqual(fetch_inbox(self.record, "unused"), [])
        self.context.assert_called_once_with(cafile="local-ca.pem")
        self.starttls.assert_called_once_with("127.0.0.1", 1143, timeout=20)
        self.implicit_tls.assert_not_called()
        self.assertEqual(self.connection.method_calls[:3], [
            call.starttls(ssl_context=self.context.return_value),
            call.login("main@example.org", "bridge-password"),
            call.select("INBOX", readonly=True),
        ])
        self.connection.logout.assert_called_once()

    def test_starttls_refusal_or_certificate_error_never_sends_login(self):
        self.connection.starttls.side_effect = [("NO", []), ssl.SSLCertVerificationError("invalid certificate")]
        for _ in range(2):
            with self.assertRaises(IntegrationError):
                fetch_inbox(self.record, "unused")
        self.assertEqual(self.connection.logout.call_count, 2)
        self.implicit_tls.assert_not_called()
        self.connection.login.assert_not_called()

    def test_other_ports_keep_implicit_tls_and_remote_bridge_hosts_are_rejected(self):
        with self.assertRaises(IntegrationError):
            fetch_inbox({**self.record, "imap_host": "other.example"}, "unused")
        self.starttls.assert_not_called()
        self.implicit_tls.assert_not_called()
        fetch_inbox({**self.record, "imap_port": 993}, "unused")
        self.implicit_tls.assert_called_once_with("127.0.0.1", 993, ssl_context=self.context.return_value, timeout=20)
        self.connection.starttls.assert_not_called()

    def test_alias_matches_exact_to_or_delivered_to_before_body_processing(self):
        headers = {
            b"1": b"To: Team <other@example.org>, Studio <Main+Studio@example.org>",
            b"2": b"To: main+studio@example.org.invalid",
            b"3": b"To: main@example.org\r\nDelivered-To: main+studio@example.org",
            b"4": b'To: "main+studio@example.org" <other@example.org>',
            b"5": b"From: main+studio@example.org\r\nSubject: main+studio@example.org",
        }

        def uid(command, identifier, query):
            if command == "search":
                return "OK", [b"1 2 3 4 5"]
            if query == "(BODY.PEEK[HEADER.FIELDS (TO DELIVERED-TO)])":
                return "OK", [(b"header", headers[identifier] + b"\r\n\r\n")]
            self.assertIn(identifier, (b"3", b"1"))
            self.assertEqual(query, "(BODY.PEEK[])")
            return "OK", [(b"header", headers[identifier] + b"\r\n\r\nmessage " + identifier)]

        self.connection.uid.side_effect = uid
        with patch("social.app.channels.integrations._mail_body", wraps=_mail_body) as parse_body:
            messages = fetch_inbox(self.record, "unused", recipient="main+studio@example.org")
        self.assertEqual([item["body"] for item in messages], ["message 3", "message 1"])
        self.assertEqual(parse_body.call_count, 2)
        self.assertEqual(set(messages[0]), {"id", "subject", "sender", "date", "body"})
