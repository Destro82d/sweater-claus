import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sweater_claus import engine


class TestEngine(unittest.TestCase):
    def test_demo_run_fixes_and_labels_honestly(self):
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.dict(os.environ, {}, clear=True):
            r = engine.run_agent(out_dir=Path(td))
            self.assertEqual(r["mode"], "demo-local")
            self.assertTrue(r["fixed"])
            p = r["pr_packet"]
            self.assertFalse(p["tests_before_ok"])
            self.assertTrue(p["tests_after_ok"])
            self.assertIn("percent / 100", p["diff"])
            self.assertEqual(p["branch"], "sweater-claus/fix-issue-42")
            demo_steps = [s for s in r["steps"] if "DEMO" in s["name"]]
            self.assertTrue(demo_steps and "No real GitHub PR" in demo_steps[0]["detail"])
            self.assertTrue((Path(td) / "pr_packet.json").exists())

    def test_live_mode_failure_never_fakes_pr(self):
        env = {"SWEATER_CONNECTOR_URL": "http://127.0.0.1:9/nope"}
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, env):
            r = engine.run_agent(out_dir=Path(td))
            self.assertEqual(r["mode"], "live-connector")
            self.assertIsNone(r["pr_packet"]["connector_result"])
            self.assertTrue(any("FAILED" in s["detail"] for s in r["steps"]))

    def test_seeded_repo_actually_fails_before_fix(self):
        self.assertFalse(engine.run_tests(engine.SEEDED)["ok"])


if __name__ == "__main__":
    unittest.main()


class TestLiveGateway(unittest.TestCase):
    """Mock connector gateway: same REST shape, no Authorization needed."""

    def test_live_flow_opens_pr_and_comments(self):
        import base64, json, threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        shop = (engine.SEEDED / "shop.py").read_text()
        test = (engine.SEEDED / "test_shop.py").read_text()
        calls = []

        class H(BaseHTTPRequestHandler):
            def _j(self, obj, code=200):
                b = json.dumps(obj).encode()
                self.send_response(code); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b))); self.end_headers()
                self.wfile.write(b)
            def do_GET(self):
                calls.append(("GET", self.path, self.headers.get("Authorization")))
                if self.path.endswith("/issues/1"):
                    self._j({"number": 1, "title": "discount bug",
                             "labels": [{"name": "bug"}], "body": "x",
                             "html_url": "https://github.com/o/r/issues/1"})
                elif "/contents/shop.py" in self.path:
                    self._j({"content": base64.b64encode(shop.encode()).decode(), "sha": "aaa"})
                elif "/contents/test_shop.py" in self.path:
                    self._j({"content": base64.b64encode(test.encode()).decode(), "sha": "bbb"})
                elif self.path.endswith("/repos/o/r"):
                    self._j({"default_branch": "main"})
                elif "/git/ref/heads/main" in self.path:
                    self._j({"object": {"sha": "deadbeefcafe"}})
                else:
                    self._j({}, 404)
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls.append(("POST", self.path, body))
                if self.path.endswith("/git/refs"):
                    self._j({"ref": body["ref"]}, 201)
                elif self.path.endswith("/pulls"):
                    self._j({"number": 2, "html_url": "https://github.com/o/r/pull/2"}, 201)
                elif self.path.endswith("/issues/1/comments"):
                    self._j({"html_url": "https://github.com/o/r/issues/1#issuecomment-9"}, 201)
                else:
                    self._j({}, 404)
            def do_PUT(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls.append(("PUT", self.path, body))
                fixed = base64.b64decode(body["content"]).decode()
                assert "percent / 100" in fixed and body["branch"] == "sweater-claus/fix-issue-1"
                self._j({"commit": {"sha": "cafef00d1234"}})
            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        env = {"SWEATER_CONNECTOR_URL": f"http://127.0.0.1:{srv.server_port}/gw",
               "SWEATER_REPO": "o/r", "SWEATER_ISSUE_NUMBER": "1"}
        try:
            with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, env):
                r = engine.run_agent(out_dir=Path(td))
        finally:
            srv.shutdown()
        self.assertTrue(r["fixed"])
        self.assertEqual(r["pr_packet"]["connector_result"]["pr_url"],
                         "https://github.com/o/r/pull/2")
        self.assertTrue(all(c[2] is None for c in calls if c[0] == "GET"),
                        "no Authorization header may be sent to gateway")
        self.assertEqual([c[0] for c in calls],
                         ["GET", "GET", "GET", "GET", "GET", "POST", "GET", "PUT", "POST", "POST"])
