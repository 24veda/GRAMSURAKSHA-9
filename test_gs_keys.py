import json, os, sys, tempfile, threading, unittest, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
TMP = tempfile.mkdtemp(); os.environ["GS_DB"] = os.path.join(TMP, "t.db"); os.environ["GS_ADMIN_TOKEN"] = "adm-token-123"
for v in ("GS_AI_PROVIDER", "GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GS_AI_MODEL"): os.environ.pop(v, None)
import gs_ai, gs_core, gs_stdlib_server

class Fake(BaseHTTPRequestHandler):      # fake OpenAI-compatible provider
    seen = []
    def log_message(self, *a): pass
    def do_POST(self):
        Fake.seen.append((self.path, self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        if self.headers.get("Authorization") != "Bearer good-key-12345": self.send_response(401); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        for t in ("OK", " done"): self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": t}}]}) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")

def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s

class T(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.fake = serve(Fake); c.app = serve(gs_stdlib_server.H)
        c.fb = "http://127.0.0.1:%d/v1" % c.fake.server_port; c.ab = "http://127.0.0.1:%d" % c.app.server_port
    @classmethod
    def tearDownClass(c): c.fake.shutdown(); c.app.shutdown()
    def api(self, path, body=None, tok="adm-token-123"):
        req = urllib.request.Request(self.ab + path, data=None if body is None else json.dumps(body).encode(), headers={"X-Admin-Token": tok, "Content-Type": "application/json"}, method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(req) as r: return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read())
    def test_validation(self):
        con = gs_core.connect(":memory:")
        for args in (("nope", "k" * 20), ("groq", "short"), ("groq", "has space in key!"), ("groq", "k" * 20, "bad model!"), ("custom", "k" * 20, "m", ""), ("custom", "k" * 20, "m", "http://evil.example.com"), ("custom", "k" * 20, "m", "ftp://x")):
            with self.assertRaises(ValueError, msg=str(args)): gs_ai.save_provider(con, *args)
        gs_ai.save_provider(con, "custom", "k" * 20, "m", "http://localhost:11434/v1")
    def test_saved_key_overrides_env_and_is_masked(self):
        con = gs_core.connect(":memory:"); env = {"GS_AI_PROVIDER": "openai", "OPENAI_API_KEY": "sk-env-ENVKEY1234"}
        self.assertEqual(gs_ai.status(env, con)["provider"], "openai")
        gs_ai.save_provider(con, "groq", "gsk_SECRETSECRET1234", "")
        st = gs_ai.status(env, con); self.assertEqual((st["provider"], st["model"], st["configured"]), ("groq", "openai/gpt-oss-120b", True))
        dump = json.dumps(gs_ai.providers_list(con, env)); self.assertNotIn("SECRETSECRET", dump); self.assertIn("...1234", dump)
        gs_ai.set_active(con, "openai"); self.assertEqual(gs_ai.status(env, con)["provider"], "openai")
        gs_ai.remove_provider(con, "groq"); self.assertFalse([p for p in gs_ai.providers_list(con, env) if p["provider"] == "groq"][0]["configured"])
    def test_admin_endpoints_end_to_end(self):
        self.assertEqual(self.api("/api/ai/providers", tok="wrong")[0], 401)
        self.assertEqual(self.api("/api/ai/keys", {"provider": "custom", "key": "good-key-12345", "model": "m1", "base": self.fb}, tok="")[0], 401)
        self.assertEqual(self.api("/api/ai/keys", {"provider": "groq", "key": "x"})[0], 422)
        code, j = self.api("/api/ai/keys", {"provider": "custom", "key": "good-key-12345", "model": "m1", "base": self.fb}); self.assertEqual(code, 200)
        self.assertNotIn("good-key", json.dumps(j))
        with urllib.request.urlopen(self.ab + "/api/ai/status") as r: st = json.loads(r.read())
        self.assertEqual((st["provider"], st["model"], st["configured"]), ("custom", "m1", True)); self.assertNotIn("good-key", json.dumps(st))
        code, j = self.api("/api/ai/test", {}); self.assertTrue(j["ok"], j)
        self.assertEqual(Fake.seen[-1][0], "/v1/chat/completions"); self.assertEqual(Fake.seen[-1][1], "Bearer good-key-12345")
        req = urllib.request.Request(self.ab + "/api/ai/chat", data=json.dumps({"session": "sess_abcdefgh", "message": "hi"}).encode(), headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req) as r: body = r.read().decode()
        self.assertIn("OK", body); self.assertIn("done", body)
        self.api("/api/ai/keys", {"provider": "custom", "key": "bad-key-1234567", "model": "m1", "base": self.fb})
        code, j = self.api("/api/ai/test", {}); self.assertFalse(j["ok"]); self.assertIn("401", j["message"]); self.assertNotIn("bad-key", json.dumps(j))
        code, j = self.api("/api/ai/keys/delete", {"provider": "custom"}); self.assertEqual(code, 200)
        with urllib.request.urlopen(self.ab + "/api/ai/status") as r: self.assertFalse(json.loads(r.read())["configured"])

if __name__ == "__main__": unittest.main()
