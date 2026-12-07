from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from store_updates import NoRedirects, api


def error(code, headers=None, body=b""):
    return HTTPError("https://api.github.com/example", code, "test", headers or {}, BytesIO(body))


class GitHubApiTests(unittest.TestCase):
    def setUp(self):
        api.cache_clear()
        self.addCleanup(api.cache_clear)

    def test_authenticated_retry_and_cache(self):
        opener = SimpleNamespace()
        with patch("store_updates.build_opener", return_value=opener), \
                patch.object(opener, "open", create=True, side_effect=[
                    error(429, {"Retry-After": "12"}), BytesIO(b"[]"),
                ]) as request, patch("store_updates.sleep") as sleep, \
                patch.dict("os.environ", {"STORE_GITHUB_API_TOKEN": "fixture"}):
            self.assertEqual(api("Owner/Project", "releases"), [])
            self.assertEqual(api("Owner/Project", "releases"), [])
        self.assertEqual(request.call_count, 2)
        req = request.call_args.args[0]
        self.assertEqual(req.full_url, "https://api.github.com/repos/Owner/Project/releases")
        self.assertEqual(req.get_header("Authorization"), "Bearer fixture")
        self.assertIsNone(NoRedirects().redirect_request(req, None, 302, "", {}, "https://example.org"))
        sleep.assert_called_once_with(12)

    def test_primary_limit_beyond_budget_defers(self):
        with patch("store_updates.build_opener") as opener, patch("store_updates.time", return_value=100), \
                patch("store_updates.sleep") as sleep:
            opener.return_value.open.side_effect = error(403, {
                "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1000",
            })
            with self.assertRaisesRegex(SystemExit, "deferring"):
                api("Owner/Project", "releases")
            sleep.assert_not_called()

    def test_unrelated_forbidden_is_not_retried(self):
        with patch("store_updates.build_opener") as opener, patch("store_updates.sleep") as sleep:
            opener.return_value.open.side_effect = error(403, body=b"Forbidden")
            with self.assertRaises(HTTPError):
                api("Owner/Project", "releases")
            sleep.assert_not_called()

    def test_secondary_limit_retries_once_then_defers(self):
        with patch("store_updates.build_opener") as opener, patch("store_updates.sleep") as sleep:
            opener.return_value.open.side_effect = [
                error(403, body=b"secondary rate limit"), error(429),
            ]
            with self.assertRaisesRegex(SystemExit, "deferring"):
                api("Owner/Project", "releases")
            sleep.assert_called_once_with(60)
            self.assertEqual(opener.return_value.open.call_count, 2)
