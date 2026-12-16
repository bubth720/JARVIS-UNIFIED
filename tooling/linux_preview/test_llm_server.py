"""GENESIS 1.1 lot 2: jarvis-llm socket server.

Protocol tests use a STUB engine (a tiny script speaking the "jarvis-linux serve" protocol); they prove the
socket, permissions, serialization and statelessness of the server, not the model. The real engine is the
opt-in RealServe test (JARVIS_LLM_TEST_MODEL + JARVIS_LINUX_BUILD_DIR, model size/SHA in the environment).
"""
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import llm_server  # noqa: E402
import router  # noqa: E402
sys.path.insert(0, str(HERE / "autonomy"))
import arbiter  # noqa: E402

STUB = r'''
import json, sys
sys.stderr.write("JARVIS_MODEL_LOADED\n"); sys.stderr.flush()
history = []
for line in sys.stdin:
    line = line.strip()
    if line == "/quit":
        break
    history.append(line)
    print(json.dumps({"answer": "écho:" + line + "|vu:" + str(len(history))}), flush=True)
'''


class Protocol(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        stub = self.root / "stub.py"
        stub.write_text(STUB)
        self.thread = threading.Thread(target=llm_server.serve, daemon=True,
                                       args=(self.root, [sys.executable, str(stub)]), kwargs={"max_requests": 3})
        self.thread.start()
        sock = self.root / "run" / "llm.sock"
        for _ in range(100):
            if sock.exists():
                break
            time.sleep(0.05)

    def test_private_socket_no_tcp_and_activity_stamp(self):
        sock = self.root / "run" / "llm.sock"
        self.assertTrue(stat.S_ISSOCK(sock.stat().st_mode))
        self.assertEqual(stat.S_IMODE(sock.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((self.root / "run").stat().st_mode), 0o700)
        self.assertEqual(llm_server.ask(self.root, "Bonjour")["answer"], "écho:Bonjour|vu:1")
        self.assertTrue((self.root / "run" / "last-activity").exists())
        src = (HERE / "llm_server.py").read_text()
        self.assertNotIn("AF_INET", src)
        self.assertEqual(llm_server.ask(self.root, "deux\nlignes")["answer"].split("|")[0], "écho:deux lignes")
        bad = socket.socket(socket.AF_UNIX)
        bad.connect(str(sock))
        bad.sendall(b"pas du json\n")
        self.assertEqual(json.loads(bad.recv(1000)), {"error": "bad_request"})
        bad.close()
        self.thread.join(5)
        self.assertFalse(sock.exists())                       # removed when the server stops


@unittest.skipUnless(os.getenv("JARVIS_LLM_TEST_MODEL") and os.getenv("JARVIS_LINUX_BUILD_DIR"),
                     "Set JARVIS_LLM_TEST_MODEL (GGUF) and JARVIS_LINUX_BUILD_DIR (jarvis-linux build)")
class RealServe(unittest.TestCase):
    def test_real_a02_model_stays_loaded(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        proc = subprocess.Popen([sys.executable, str(HERE / "llm_server.py"), os.environ["JARVIS_LLM_TEST_MODEL"]],
                                env=dict(os.environ, JARVIS_ROOT=str(root)), stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(json.loads(proc.stdout.readline())["state"], "ready")
            first = llm_server.ask(root, "Quelle est la capitale de la France ? Réponds en un mot.")
            second = llm_server.ask(root, "Quelle est la capitale de l'Italie ? Réponds en un mot.")
            # Service mechanics (resident model, two independent requests); answer quality is model-dependent
            # and is measured by the quality benches, not here. The answers are recorded in the report.
            for reply in (first, second):
                self.assertTrue(reply["answer"].strip())
                self.assertGreater(reply["seconds"], 0)
            out = os.getenv("JARVIS_LLM_TEST_REPORT")
            if out:
                Path(out).write_text(json.dumps({"first": first, "second": second}, ensure_ascii=False, indent=1))
        finally:
            proc.terminate()
            proc.wait(30)


# ------------------------------------------------------------------ GENESIS 1.2 lot M: streaming, routing, residents
JSON_STUB = r'''
import json, sys
name = sys.argv[1]
sys.stderr.write("JARVIS_MODEL_LOADED\n"); sys.stderr.flush()
for line in sys.stdin:
    line = line.strip()
    if line == "/quit":
        break
    req = json.loads(line)
    words = ["Bonjour", " de ", name]
    if req.get("stream"):
        for w in words:
            print(json.dumps({"delta": w}), flush=True)
    print(json.dumps({"answer": "".join(words), "first_token_ms": 5, "system_seen": req.get("system", "")[:7]}), flush=True)
'''


class TwoSpeed(unittest.TestCase):
    def start(self, requests, deep=True):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        stub = self.root / "stub.py"
        stub.write_text(JSON_STUB)
        fast = lambda: llm_server.Child([sys.executable, str(stub), "rapide"])
        deep_factory = (lambda: llm_server.Child([sys.executable, str(stub), "profond"])) if deep else None
        self.thread = threading.Thread(target=llm_server.serve, daemon=True, args=(self.root, None),
                                       kwargs={"max_requests": requests, "child_factory": fast,
                                               "deep_factory": deep_factory})
        self.thread.start()
        for _ in range(200):
            if (self.root / "run" / "llm.sock").exists():
                break
            time.sleep(0.05)

    def wait_deep(self, loaded=True):
        for _ in range(100):
            reply = llm_server.ask(self.root, "analyse en detail ce point", model="deep")
            if (reply["model"] == "deep") == loaded:
                return reply
            time.sleep(0.05)
        self.fail("état du modèle profond inattendu")

    def test_streaming_relay_and_system_instruction(self):
        self.start(2, deep=False)
        pieces = []
        reply = llm_server.ask(self.root, "Salut", on_delta=pieces.append, system="Pandore : tutoie.")
        self.assertEqual(pieces, ["Bonjour", " de ", "rapide"])
        self.assertEqual(reply["answer"], "Bonjour de rapide")
        self.assertEqual(reply["system_seen"], "Pandore")
        self.assertEqual((reply["model"], reply["route"]), ("fast", "short"))
        bad = llm_server.ask(self.root, "x", max_tokens=0)
        self.assertEqual(bad, {"error": "bad_request"})

    def test_routing_and_deep_unloaded_during_training(self):
        self.start(40)
        self.assertEqual(self.wait_deep()["route"], "explicit")
        self.assertEqual(llm_server.ask(self.root, "Quelle heure est-il ?", system="s")["model"], "fast")
        self.assertEqual(llm_server.ask(self.root, "Compare ces deux offres", system="s")["route"], "keyword:compare")
        self.assertEqual(llm_server.ask(self.root, "Compare ces deux offres", system="s", channel="voice")["model"],
                         "fast")
        with arbiter.heavy("train_adapter_v1", self.root) as held:
            self.assertTrue(held)
            reply = self.wait_deep(loaded=False)
            self.assertEqual(reply["route"], "deep_unavailable")
            self.assertTrue((self.root / "run" / "llm-deep-unloaded").exists())
        self.wait_deep(loaded=True)
        self.assertFalse((self.root / "run" / "llm-deep-unloaded").exists())


class Routing(unittest.TestCase):
    def test_rule_is_deterministic_and_bounded(self):
        cfg = dict(router.DEFAULTS)
        self.assertEqual(router.route({"prompt": "Salut"}, cfg, True), ("fast", "short"))
        self.assertEqual(router.route({"prompt": "x" * 300}, cfg, True), ("deep", "long_prompt"))
        self.assertEqual(router.route({"prompt": "Rédige une lettre"}, cfg, True), ("deep", "keyword:redige"))
        self.assertEqual(router.route({"prompt": "Rédige une lettre"}, cfg, False), ("fast", "deep_unavailable"))
        with self.assertRaises(ValueError):
            router.route({"prompt": "a", "model": "gpt"}, cfg, True)
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "config").mkdir()
        (root / "config" / "routing.json").write_text(json.dumps({"deep_min_chars": 100}))
        self.assertEqual(router.load_config(root)["deep_min_chars"], 100)
        for bad in ({"deep_min_chars": 1}, {"inconnu": 1}, {"voice_always_fast": "oui"}):
            (root / "config" / "routing.json").write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                router.load_config(root)


if __name__ == "__main__":
    unittest.main()
