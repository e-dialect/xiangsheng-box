"""Password boundary tests. The upstream and all credentials are synthetic."""

from email.message import Message
import json
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from user.view.hinghwa_login import _authenticate, UpstreamUnavailable


@override_settings(HINGHWA_ORIGINAL_LOGIN_HOST="api.pxm.example.invalid")
class OriginalServiceTransportTests(SimpleTestCase):
    def setUp(self):
        replacement = patch("user.view.hinghwa_login.http.client.HTTPSConnection")
        self.connection = replacement.start()
        self.addCleanup(replacement.stop)
        self.channel = self.connection.return_value
        self.response = self.channel.getresponse.return_value.__enter__.return_value
        self.response.headers = Message()
        self.response.headers["Content-Type"] = "application/json; charset=utf-8"
        self.response.status = 200
        self.response.read.return_value = b'{"id":17,"token":"never-local"}'

    def test_fixed_tls_receiver_preserves_the_supplied_password_and_returns_only_id(
        self,
    ):
        self.assertEqual(_authenticate("旧账号", "  合成口令  "), 17)
        args, options = self.connection.call_args
        self.assertEqual(args, ("api.pxm.example.invalid",))
        self.assertTrue(options["context"].check_hostname)
        self.assertLessEqual(options["timeout"], 6)
        args, options = self.channel.request.call_args
        self.assertEqual(args, ("POST", "/login"))
        self.assertEqual(
            json.loads(options["body"]),
            {"username": "旧账号", "password": "  合成口令  "},
        )
        self.assertEqual(
            set(options["headers"]), {"Content-Type", "Accept", "Cache-Control"}
        )
        self.channel.close.assert_called_once()

    def test_bad_credentials_never_return_a_provider_diagnostic(self):
        self.response.status = 401
        self.assertIsNone(_authenticate("sample", "synthetic"))
        self.response.read.assert_not_called()
        self.channel.close.assert_called_once()

    def test_reject_redirects_invalid_json_duplicates_or_unexpected_response(self):
        for status, body in (
            (302, b""),
            (429, b""),
            (500, b"internal message"),
            (200, b'{"id":1,"id":42,"token":"not-valid"}'),
            (200, b'{"id":true,"token":"not-valid"}'),
            (200, b'{"id":"1","token":"not-valid"}'),
            (200, b'{"id":1}'),
            (200, b'{"id":-4,"token":"not-valid"}'),
            (200, b"[" * 18000),
            (200, b"<html></html>"),
        ):
            with self.subTest(status=status, body_length=len(body)):
                self.response.status = status
                self.response.read.return_value = body
                with self.assertRaises(UpstreamUnavailable) as error:
                    _authenticate("sample", "synthetic")
                self.assertEqual(str(error.exception), "")
        self.assertEqual(self.connection.call_count, 10)
        self.assertEqual(self.channel.request.call_count, 10)
        self.assertEqual(self.channel.close.call_count, 10)

    def test_content_type_and_timeouts_fail_closed_without_second_request(self):
        self.response.headers.replace_header("Content-Type", "text/html")
        with self.assertRaises(UpstreamUnavailable):
            _authenticate("sample", "synthetic")
        self.channel.request.side_effect = TimeoutError("environment detail")
        with self.assertRaises(UpstreamUnavailable) as error:
            _authenticate("sample", "synthetic")
        self.assertEqual(str(error.exception), "")
        self.assertEqual(self.channel.request.call_count, 2)
        self.assertEqual(self.channel.close.call_count, 2)
