"""jarvis-llm (GENESIS 1.1 lot 2): the answering model kept loaded behind a private Unix socket.

- One child process "jarvis-linux serve MODEL" (A02, model loaded once); no TCP port is ever opened.
- Socket $R/run/llm.sock, mode 0600, in a 0700 directory: only the owner's account can connect.
- Protocol: one JSON line per connection: {"prompt": "..."} -> {"answer": "...", "seconds": s} or {"error": code}.
- Requests are serialized (one at a time) and stateless: the child clears its history before each request,
  so nothing leaks from one client or session to another.
- Each request touches $R/run/last-activity: short training only starts after 30 idle minutes.
- If the child dies, the server exits non-zero and systemd restarts it (Restart=on-failure).
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "autonomy"))
import arbiter  # noqa: E402

MAX_REQUEST = 4096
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


def handle(conn, child, root):
    conn.settimeout(10)
    data = b""
    while not data.endswith(b"\n") and len(data) <= MAX_REQUEST:
        chunk = conn.recv(1024)
        if not chunk:
            break
        data += chunk
    try:
        request = json.loads(data)
        prompt = request["prompt"]
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode()) > MAX_REQUEST:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        reply = {"error": "bad_request"}
    else:
        arbiter.touch_activity(root)
        start = time.monotonic()
        reply = child.ask(prompt)
        reply["seconds"] = round(time.monotonic() - start, 3)
    conn.sendall(json.dumps(reply, ensure_ascii=False).encode() + b"\n")


def serve(root, command, env=None, max_requests=None, child_factory=None):
    server, path = prepare_socket(root)
    child = child_factory() if child_factory else Child(command, env)
    print(json.dumps({"state": "ready", "socket": str(path)}), flush=True)
    served = 0
    try:
        while max_requests is None or served < max_requests:
            conn, _ = server.accept()
            with conn:
                try:
                    handle(conn, child, root)
                except (OSError, socket.timeout):
                    pass
            served += 1
    finally:
        child.close()
        server.close()
        path.unlink(missing_ok=True)


def ask(root, prompt, timeout=REQUEST_SECONDS):
    """Client helper (CLI, skills, dashboard): one request over the private socket."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(str(Path(root) / "run" / "llm.sock"))
        s.sendall(json.dumps({"prompt": prompt}, ensure_ascii=False).encode() + b"\n")
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
    return json.loads(data)


SIZE_CLASS = {"0.6b": "0.6b", "1.7b": "1.7b"}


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


def start(root, models):
    """Load the first model that works; any fallback marks the service as degraded (jarvis-health)."""
    marker = Path(root) / "run" / "llm-degraded"
    for index, c in enumerate(models):
        env = dict(os.environ, JARVIS_LINUX_MODEL=c["size"], JARVIS_LINUX_MODEL_SHA256=c["sha256"],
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


def main():
    root = Path(os.environ.get("JARVIS_ROOT", Path.home() / ".local/share/jarvis"))
    if len(sys.argv) == 3 and sys.argv[1] == "ask":
        print(json.dumps(ask(root, sys.argv[2]), ensure_ascii=False))
        return
    if len(sys.argv) != 2:
        raise SystemExit("Usage : llm_server.py auto | llm_server.py CHEMIN_GGUF | llm_server.py ask \"question\"")
    if sys.argv[1] == "auto":
        (Path(root) / "run").mkdir(parents=True, exist_ok=True, mode=0o700)
        serve(root, None, child_factory=lambda: start(root, candidates(root)))
    else:
        serve(root, ["bash", str(HERE / "jarvis-linux"), "serve", sys.argv[1]])


if __name__ == "__main__":
    main()
