"""Check private release access and error handling with a stub GitHub endpoint."""

from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from tools import build


class Response(BytesIO):
    headers = {}


def error(code):
    return HTTPError(build.API, code, "HTTP error", {}, BytesIO())


class DownloadTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.target = Path(directory.name) / "bundle.zip"
        self.lock = {"asset_id": 123, "sha256": "a" * 64}
        self.env = patch.dict(
            build.os.environ, AIDER_ASSET_TOKEN='  "Bearer test-only"  '
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        stub = patch.object(build.urllib.request, "build_opener")
        self.open = stub.start().return_value.open
        self.addCleanup(stub.stop)

    def fetch(self, *responses):
        self.open.side_effect = responses
        build.download_asset(self.lock, "bundle.zip", self.target)

    def test_whitespace_and_authorization_prefix(self):
        self.fetch(Response(b"data"))
        request = self.open.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer test-only")
        self.assertEqual(request.get_header("Accept"), "application/octet-stream")
        redirect = build.SafeRedirect().redirect_request(
            request,
            None,
            302,
            "Found",
            {},
            "https://release-assets.githubusercontent.com/test",
        )
        self.assertIsNone(redirect.get_header("Authorization"))
        self.assertEqual(self.target.read_bytes(), b"data")

    def test_private_repository_not_selected(self):
        with self.assertRaisesRegex(build.AssetError, "Repository access") as raised:
            self.fetch(error(404), error(404), error(404))
        self.assertIn("safety_drone_model", str(raised.exception))
        self.assertNotIn("test-only", str(raised.exception))
        self.assertFalse(self.target.exists())

    def test_private_release_missing_but_repository_visible(self):
        with self.assertRaisesRegex(build.AssetError, "repository is visible"):
            self.fetch(error(404), error(404), Response(b"{}"))

    def test_expired_token(self):
        with self.assertRaisesRegex(build.AssetError, "401"):
            self.fetch(error(401))
        self.assertEqual(self.open.call_count, 1)

    def test_new_id_for_same_bytes(self):
        self.fetch(error(404), self.release("a" * 64), Response(b"data"))
        self.assertIn(
            "/releases/tags/flight-lab-assets-v1",
            self.open.call_args_list[1].args[0].full_url,
        )
        self.assertTrue(self.open.call_args.args[0].full_url.endswith("/assets/456"))

    def test_changed_bytes_rejected(self):
        with self.assertRaisesRegex(build.AssetError, "checksum changed"):
            self.fetch(error(404), self.release("b" * 64))
        self.assertFalse(self.target.exists())

    def release(self, sha):
        return Response(
            json.dumps(
                dict(
                    assets=[
                        dict(
                            id=456,
                            name="bundle.zip",
                            state="uploaded",
                            digest="sha256:" + sha,
                        )
                    ]
                )
            ).encode()
        )
