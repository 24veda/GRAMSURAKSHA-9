import json, os, sys, unittest, urllib.error
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gs_bt_bridge as b

class R:
    def __init__(s, body=b"", status=201): s.body, s.status = body, status
    def __iter__(s): return iter(s.body.splitlines(True))
    def __enter__(s): return s
    def __exit__(s, *a): pass

class T(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(b.parse_line(b'{"water_level_cm":5.2,"valid":true}\r\n')["water_level_cm"], 5.2)
        for bad in (b"", b"garbage", b'{"a":', b"[1]", b"\xff\xfe{x}"): self.assertIsNone(b.parse_line(bad))
    def test_run_posts_only_good_lines_with_hardware_source(self):
        seen = []
        def op(req, timeout=0): seen.append((req.full_url, dict(req.header_items()), json.loads(req.data))); return R()
        n = b.run([b"noise", b'{"water_level_cm":4.0,"temperature_c":null}', b"{broken"], "http://h:8000", "uno-1", "tok", opener=op, log=lambda m: None)
        self.assertEqual(n, 1); u, h, body = seen[0]
        self.assertEqual(u, "http://h:8000/api/ingest"); self.assertEqual(h["X-device-id"], "uno-1"); self.assertEqual(h["X-device-token"], "tok")
        self.assertEqual(body["source"], "hardware"); self.assertIsNone(body["temperature_c"])
    def test_server_errors_do_not_stop_the_loop(self):
        logs = []
        def op(req, timeout=0): raise urllib.error.HTTPError(req.full_url, 422, "bad", {}, None)
        self.assertEqual(b.run([b'{"a":1}', b'{"a":2}'], "http://h", "d", "t", opener=op, log=logs.append), 0); self.assertEqual(len(logs), 2); self.assertIn("422", logs[0])
    def test_ai_summary_reads_stream(self):
        body = b'data: {"t": "Level "}\n\ndata: {"t": "rising"}\n\ndata: {"done": true}\n\n'
        def op(req, timeout=0): return R(body) if "ai/chat" in req.full_url else R()
        t = [0]; clk = lambda: t.__setitem__(0, t[0] + 100) or t[0]; logs = []
        b.run([b'{"a":1}'], "http://h", "d", "t", ai_every=50, opener=op, clock=clk, log=logs.append)
        self.assertTrue(any(l == "AI: Level rising" for l in logs))

    def test_serial_reconnects_after_drop(self):
        class SE(Exception): pass
        class Mod:
            SerialException = SE; opens = 0
            class Serial:
                def __init__(s, port, baud, timeout=0):
                    Mod.opens += 1
                    if Mod.opens == 1: raise SE("no port yet")
                    s.q = [b'{"a":1}\n', SE("dropped")] if Mod.opens == 2 else [b'{"a":2}\n']
                def __enter__(s): return s
                def __exit__(s, *a): pass
                def readline(s):
                    x = s.q.pop(0) if s.q else b""
                    if isinstance(x, Exception): raise x
                    return x
        got, logs = [], []
        try:
            for l in b.serial_lines("COMX", 9600, 0, logs.append, Mod, lambda s: None):
                got.append(l)
                if len(got) == 2: break
        except KeyboardInterrupt: pass
        self.assertEqual(got, [b'{"a":1}\n', b'{"a":2}\n']); self.assertGreaterEqual(Mod.opens, 3); self.assertTrue(any("Retrying" in x for x in logs))

if __name__ == "__main__": unittest.main()
