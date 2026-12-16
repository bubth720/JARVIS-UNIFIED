"""jarvis-llm (GENESIS 1.1 lot 2, extended by GENESIS 1.2 lot M): answering models kept loaded behind a private
Unix socket.

- One child process "jarvis-linux serve MODEL" (A02, model loaded once); no TCP port is ever opened.
- Socket $R/run/llm.sock, mode 0600, in a 0700 directory: only the owner's account can connect.
- Protocol: one JSON line per connection: {"prompt": "..."} -> {"answer": "...", "seconds": s} or {"error": code}.
- Requests are serialized (one at a time) and stateless: the child clears its history before each request,
  so nothing leaks from one client or session to another.
- Each request touches $R/run/last-activity: short training only starts after 30 idle minutes.
- If the child dies, the server exits non-zero and systemd restarts it (Restart=on-failure).

GENESIS 1.2 lot M additions (backward compatible: a request with only "prompt" behaves exactly as before):
- Extended request: {"prompt", "system", "stream", "max_tokens", "model": "fast"|"deep", "channel": "voice"|...}.
  "system" is the subordinate instruction (Pandore's) kept by A02 under its fixed rules.
- Streaming: with "stream": true the server relays {"delta": "..."} lines as A02 produces them, then the final
  {"answer", "first_token_ms", "model", "route", "seconds", ...} line.
- Two residents: "fast" (1.7B) and, with the tower engine, "deep" (Gemma 4, $R/models/answer.json "deep").
  router.py chooses, deterministically. While a training job holds the arbiter (night), the deep model is
  unloaded to free memory and reloaded afterwards in the background; requests then go to the fast model.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "autonomy"))
import arbiter  # noqa: E402
import router  # noqa: E402

MAX_REQUEST = 16384
REQUEST_SECONDS = 240


class Child:
    def __init__(self, command, env=None):
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env=env)
        while True:                                   # wait for the model to be loaded (A02 marker on stderr)
            line = self.proc.stderr.readline()
            if not line:
                raise SystemExit("JARVIS LLM : le modèle n'a pas pu être chargé.")
            if line.strip() == b"JARVIS_MODEL_LOADED":
                break

    def ask(self, prompt):
        if self.proc.poll() is not None:
            raise SystemExit("JARVIS LLM : moteur arrêté.")
        self.proc.stdin.write(prompt.replace("\n", " ").encode("utf-8") + b"\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise SystemExit("JARVIS LLM : moteur arrêté.")
        return json.loads(line)

    def ask_json(self, request, on_delta=None):
        """GENESIS 1.2 request: one JSON line in; zero or more {"delta"} lines, then the final object, out."""
        if self.proc.poll() is not None:
            raise SystemExit("JARVIS LLM : moteur arrêté.")
        self.proc.stdin.write(json.dumps(request, ensure_ascii=False).encode("utf-8") + b"\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise SystemExit("JARVIS LLM : moteur arrêté.")
            reply = json.loads(line)
            if "delta" in reply and len(reply) == 1:
                if on_delta:
                    on_delta(reply["delta"])
                continue
            return reply

    def close(self):
        try:
            self.proc.stdin.write(b"/quit\n")
            self.proc.stdin.flush()
            self.proc.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()


def prepare_socket(root):
    run = Path(root) / "run"
    run.mkdir(parents=True, exist_ok=True, mode=0o700)
    if run.stat().st_mode & 0o077:
        raise SystemExit("JARVIS LLM : le dossier run doit être privé (0700).")
    path = run / "llm.sock"
    if path.exists() or path.is_symlink():
        path.unlink()
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old = os.umask(0o177)
    try:
        server.bind(str(path))
    finally:
        os.umask(old)
    server.listen(4)
    return server, path


class Residents:
    """The loaded models. "fast" is mandatory; "deep" is optional, unloaded during training, reloaded after."""

    def __init__(self, fast, deep_factory=None, root=None):
        self.fast, self.deep, self.deep_factory, self.root = fast, None, deep_factory, root
        self.lock = threading.Lock()
        self.loading = None

    def training(self):
        held = arbiter.holder(self.root)
        return bool(held) and str(held.get("holder", "")).startswith("train")

    def maintain(self):
        """Unload the deep model while a training job runs; start its reload in the background once it is over."""
        if not self.deep_factory:
            return
        marker = Path(self.root) / "run" / "llm-deep-unloaded"
        if self.training():
            with self.lock:
                deep, self.deep = self.deep, None
            if deep:
                deep.close()
                marker.write_text(json.dumps({"reason": "training", "since": int(time.time())}))
            return
        with self.lock:
            if self.deep or (self.loading and self.loading.is_alive()):
                return

        def load():
            try:
                child = self.deep_factory()
            except SystemExit:
                return
            with self.lock:
                self.deep = child
            marker.unlink(missing_ok=True)
        self.loading = threading.Thread(target=load, daemon=True)
        self.loading.start()

    def pick(self, target):
        with self.lock:
            return self.deep if target == "deep" and self.deep else self.fast

    def close(self):
        if self.loading and self.loading.is_alive():
            self.loading.join(5)
        for child in (self.deep, self.fast):
            if child:
                child.close()


def read_request(conn):
    conn.settimeout(10)
    data = b""
    while not data.endswith(b"\n") and len(data) <= MAX_REQUEST:
        chunk = conn.recv(4096)
        if not chunk:
            break
        data += chunk
    request = json.loads(data)
    prompt = request["prompt"]
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode()) > MAX_REQUEST:
        raise ValueError
    extended = set(request) - {"prompt"}
    if extended - {"system", "stream", "max_tokens", "model", "channel"}:
        raise ValueError
    if "system" in request and (not isinstance(request["system"], str) or len(request["system"].encode()) > 8192):
        raise ValueError
    if "stream" in request and not isinstance(request["stream"], bool):
        raise ValueError
    if "max_tokens" in request and (not isinstance(request["max_tokens"], int) or isinstance(request["max_tokens"], bool)
                                    or not 1 <= request["max_tokens"] <= 1024):
        raise ValueError
    if "channel" in request and request["channel"] not in ("voice", "text", "skill", "mission"):
        raise ValueError
    return request, bool(extended)


def send(conn, obj):
    conn.sendall(json.dumps(obj, ensure_ascii=False).encode() + b"\n")


def handle(conn, residents, root, config=None):
    if not isinstance(residents, Residents):              # GENESIS 1.1 callers pass a single child
        residents = Residents(residents, root=root)
    try:
        request, extended = read_request(conn)
        target, reason = router.route(request, config or router.DEFAULTS, residents.deep is not None)
    except (ValueError, KeyError, TypeError):
        send(conn, {"error": "bad_request"})
        return
    arbiter.touch_activity(root)
    start = time.monotonic()
    child = residents.pick(target)
    if not extended:
        reply = child.ask(request["prompt"])               # exact GENESIS 1.1 behaviour
    else:
        forward = {k: request[k] for k in ("prompt", "system", "stream", "max_tokens") if k in request}
        on_delta = (lambda piece: send(conn, {"delta": piece})) if request.get("stream") else None
        reply = child.ask_json(forward, on_delta)
        reply.update(model=target if child is residents.deep else "fast", route=reason)
    reply["seconds"] = round(time.monotonic() - start, 3)
    send(conn, reply)


def serve(root, command, env=None, max_requests=None, child_factory=None, deep_factory=None):
    server, path = prepare_socket(root)
    fast = child_factory() if child_factory else Child(command, env)
    residents = Residents(fast, deep_factory, root)
    try:
        config = router.load_config(root)
    except ValueError as refused:
        print(json.dumps({"state": "routing_config_refused", "detail": str(refused)}), flush=True)
        config = dict(router.DEFAULTS)
    residents.maintain()
    server.settimeout(15)
    print(json.dumps({"state": "ready", "socket": str(path), "deep": bool(deep_factory)}), flush=True)
    served = 0
    try:
        while max_requests is None or served < max_requests:
            try:
                conn, _ = server.accept()
            except socket.timeout:
                residents.maintain()
                continue
            with conn:
                try:
                    handle(conn, residents, root, config)
                except (OSError, socket.timeout):
                    pass
            served += 1
            residents.maintain()
    finally:
        residents.close()
        server.close()
        path.unlink(missing_ok=True)


def ask(root, prompt, timeout=REQUEST_SECONDS, on_delta=None, **options):
    """Client helper (CLI, skills, dashboard, Pandore, voice): one request over the private socket.
    options: system, stream, max_tokens, model, channel. With on_delta, streaming is requested and every chunk is
    passed to on_delta as it arrives; the final reply is returned."""
    request = dict(options, prompt=prompt)
    if on_delta:
        request["stream"] = True
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(str(Path(root) / "run" / "llm.sock"))
        s.sendall(json.dumps(request, ensure_ascii=False).encode() + b"\n")
        buffer = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                reply = json.loads(line)
                if "delta" in reply and len(reply) == 1:
                    if on_delta:
                        on_delta(reply["delta"])
                    continue
                return reply
    return json.loads(buffer)


SIZE_CLASS = {"0.6b": "0.6b", "1.7b": "1.7b"}
DEEP_ALIASES = ("gemma4-26b", "qwen3.6-35b", "4b")


def candidates(root):
    """Models to try, in order: the owner-approved promoted model, then $R/models/answer.json (main model first,
    the 1.7B fallback last). Each entry: {"path", "bytes", "sha256", "size": "0.6b"|"1.7b"}."""
    root = Path(root)
    out = []
    active = root / "state" / "learning" / "active.json"
    if active.exists():
        a = json.loads(active.read_text())
        if a.get("model") and a.get("student") in SIZE_CLASS and Path(a["model"]).exists():
            out.append({"path": a["model"], "bytes": Path(a["model"]).stat().st_size, "sha256": a["model_sha256"],
                        "size": a["student"], "origin": "promoted"})
    answer = root / "models" / "answer.json"
    if answer.exists():
        for c in json.loads(answer.read_text())["candidates"]:
            out.append(dict(c, origin="catalog"))
    return out


def deep_candidate(root):
    """$R/models/answer.json "deep": {"path", "bytes", "sha256", "alias": "gemma4-26b"} (tower engine only)."""
    answer = Path(root) / "models" / "answer.json"
    if not answer.exists():
        return None
    deep = json.loads(answer.read_text()).get("deep")
    if not deep:
        return None
    if deep.get("alias") not in DEEP_ALIASES:
        raise SystemExit("JARVIS LLM : modèle profond inconnu.")
    return deep


def start(root, models):
    """Load the first model that works; any fallback marks the service as degraded (jarvis-health)."""
    marker = Path(root) / "run" / "llm-degraded"
    for index, c in enumerate(models):
        env = dict(os.environ, JARVIS_LINUX_MODEL=c.get("alias") or c["size"], JARVIS_LINUX_MODEL_SHA256=c["sha256"],
                   JARVIS_LINUX_MODEL_BYTES=str(c["bytes"]))
        env.setdefault("JARVIS_LINUX_BUILD_DIR", str(Path(root) / "build"))
        try:
            child = Child(["bash", str(HERE / "jarvis-linux"), "serve", c["path"]], env)
        except SystemExit:
            continue
        if index:
            marker.write_text(json.dumps({"loaded": c["path"], "rank": index}))
        else:
            marker.unlink(missing_ok=True)
        return child
    raise SystemExit("JARVIS LLM : aucun modèle n'a pu être chargé.")


def start_deep(root, c):
    env = dict(os.environ, JARVIS_LINUX_MODEL=c["alias"], JARVIS_LINUX_MODEL_SHA256=c["sha256"],
               JARVIS_LINUX_MODEL_BYTES=str(c["bytes"]), JARVIS_LINUX_ENGINE="tower")
    env.setdefault("JARVIS_LINUX_BUILD_DIR", str(Path(root) / "build"))
    return Child(["bash", str(HERE / "jarvis-linux"), "serve", c["path"]], env)


def main():
    root = Path(os.environ.get("JARVIS_ROOT", Path.home() / ".local/share/jarvis"))
    if len(sys.argv) == 3 and sys.argv[1] == "ask":
        print(json.dumps(ask(root, sys.argv[2]), ensure_ascii=False))
        return
    if len(sys.argv) != 2:
        raise SystemExit("Usage : llm_server.py auto | llm_server.py CHEMIN_GGUF | llm_server.py ask \"question\"")
    if sys.argv[1] == "auto":
        (Path(root) / "run").mkdir(parents=True, exist_ok=True, mode=0o700)
        deep = deep_candidate(root) if os.environ.get("JARVIS_LINUX_ENGINE") == "tower" else None
        deep_factory = (lambda: start_deep(root, deep)) if deep else None
        serve(root, None, child_factory=lambda: start(root, candidates(root)), deep_factory=deep_factory)
    else:
        serve(root, ["bash", str(HERE / "jarvis-linux"), "serve", sys.argv[1]])


if __name__ == "__main__":
    main()
