"""Version-pinned local inference adapter. No user-supplied argv, tools or URLs."""

import http.client
import json
import os
import re
import secrets
import socket
import stat
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

HOST, PORT = "127.0.0.1", 18088
RUNTIME = Path("/opt/homebrew/Cellar/llama.cpp/0.9.0/bin/llama-server")
BUILD = "b12110-cd959bae9"
CONTEXT = 3072
ENV = {"LANG": "en_US.UTF-8", "PATH": "/usr/bin:/bin", "HOME": "/var/empty"}
REPO = Path(__file__).resolve().parents[1]
# Provider failures never include paths, raw text, headers or system diagnostics.
ERRORS = (
    OSError,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
    http.client.HTTPException,
    RecursionError,
    subprocess.SubprocessError,
    OverflowError,
)


@dataclass(frozen=True)
class Catalog:
    provider: str
    models: dict[str, Path]
    auto: str
    light: str


@dataclass(frozen=True)
class Request:
    instruction: str
    data: dict
    schema: dict
    max_tokens: int = 56


@dataclass(frozen=True)
class Completion:
    data: dict
    first_ms: float
    total_ms: float
    tokens: int


class Provider(Protocol):
    """Implement in trusted code, never via names/paths imported from config."""

    path: Path

    def start(self) -> None: ...
    def alive(self) -> bool: ...
    def healthy(self) -> bool: ...
    def complete(self, request: Request, cancel: threading.Event, timeout: float) -> Completion: ...
    def stop(self) -> None: ...


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw, object_pairs_hook=_unique)


def _file(path: Path):
    info = path.lstat()
    if not path.is_absolute() or not stat.S_ISREG(info.st_mode) or path.resolve().is_relative_to(REPO):
        raise ValueError("Expected external regular file")
    return info


def runtime_compatible() -> bool:
    try:
        version = subprocess.check_output(
            [str(RUNTIME), "--version"], env=ENV, stderr=subprocess.STDOUT, text=True, timeout=3
        )
        return "version: 0.9.0 (build 12110, commit cd959bae9)" in version.splitlines()
    except ERRORS:
        return False


def catalog() -> Catalog | None:
    if os.getenv("ERP_AI_ENABLED") != "1":
        return None
    try:
        path = Path(os.environ["ERP_AI_CONFIG"])
        info = _file(path)
        if info.st_nlink != 1 or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_size > 16384:
            return None
        return validate_registry(decode(path.read_bytes()))
    except ERRORS:
        return None


def validate_registry(obj) -> Catalog | None:
    try:
        if set(obj) != {"provider", "models", "auto", "light"} or obj["provider"] not in PROVIDERS:
            return None
        models = obj["models"]
        if not 1 <= len(models) <= 16 or obj["auto"] not in models or obj["light"] not in models:
            return None
        registered = {}
        for tag, local in models.items():
            weight = Path(local)
            if (
                not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,47}", tag)
                or weight.suffix != ".gguf"
                or weight.name.lower().startswith("mmproj")
                or _file(weight).st_size > 8 * 1024**3
            ):
                return None
            with weight.open("rb") as stream:
                if stream.read(4) != b"GGUF":
                    return None
            registered[tag] = weight
        return Catalog(obj["provider"], registered, obj["auto"], obj["light"])
    except ERRORS:
        return None


def memory() -> tuple[int, float]:
    """macOS pressure level (1=normal) and system swap used in MiB."""
    if sys.platform != "darwin":
        raise OSError("Unverified runtime")
    values = subprocess.check_output(
        ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level", "vm.swapusage"],
        stderr=subprocess.DEVNULL,
        env={"LC_ALL": "C"},
        text=True,
        timeout=1,
    ).splitlines()
    used = re.search(r"used\s*=\s*(\d+(?:\.\d+)?)M", values[1])
    if not used:
        raise ValueError("No memory telemetry")
    return int(values[0]), float(used[1])


class MemoryPressure(OSError):
    """An explicit local protection decision, distinct from a missing runtime."""


class Guard:
    def __init__(self):
        pressure, self.base = memory()
        self.warn_since = None
        if pressure != 1:
            raise MemoryPressure("Insufficient headroom")

    def safe(self):
        pressure, usage = memory()
        if pressure == 1:
            self.warn_since = None
        elif self.warn_since is None:
            self.warn_since = time.monotonic()
        return (
            pressure in (1, 2)
            and usage - self.base <= 256
            and (
                self.warn_since is None
                or time.monotonic() - self.warn_since < (5 if usage - self.base > 64 else 35)
            )
        )


@contextmanager
def interruptible(sock, events, deadline):
    """Unblock even before the first byte or during a stalled socket.readline()."""
    done = threading.Event()

    def watch():
        while not done.wait(0.04):
            if time.monotonic() >= deadline or any(event.is_set() for event in events):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                break

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        yield
    finally:
        done.set()
        watcher.join(0.15)


def _sse(stream, alias, started):
    """Decode only this build's content-only SSE subset; return no partial results."""
    pieces = []
    first = None
    limit = 98304
    stopped = False
    tokens = 0
    while limit > 0:
        line = stream.readline(16384)
        if not line.endswith(b"\n"):
            break
        limit -= len(line)
        if limit < 0:
            break
        line = line.strip()
        if not line or line.startswith(b":"):
            continue
        if line == b"data: [DONE]" and stopped and first is not None:
            return Completion(decode("".join(pieces)), first, (time.monotonic() - started) * 1000, tokens)
        if not line.startswith(b"data: ") or stopped:
            break
        item = decode(line[6:])
        if item["model"] != alias or item["system_fingerprint"] != BUILD or len(item["choices"]) != 1:
            break
        choice = item["choices"][0]
        if choice["finish_reason"] not in (None, "stop") or choice["index"] != 0:
            break
        delta = choice["delta"]
        if set(delta) - {"role", "content"} or delta.get("role", "assistant") != "assistant":
            break
        fragment = delta.get("content")
        if fragment is not None and not isinstance(fragment, str):
            break
        if fragment:
            if first is None:
                first = (time.monotonic() - started) * 1000
            pieces.append(fragment)
        if choice["finish_reason"] == "stop":
            stopped = True
            tokens = int(item.get("timings", {}).get("predicted_n", 0))
    raise ValueError("Incomplete or unexpected model stream")


class LlamaCpp:
    """One owned process; nonce-checked health and a per-launch key on stdin."""

    def __init__(self, path: Path):
        self.path = path
        self.process = None
        self._stop = threading.Event()
        self._alias = "erp-" + secrets.token_hex(16)
        self._key = secrets.token_urlsafe(32)

    def start(self):
        with socket.socket() as test:
            test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            test.bind((HOST, PORT))
        if not runtime_compatible():
            raise OSError("Unsupported local runtime")
        args = [
            str(RUNTIME),
            "-m",
            str(self.path),
            "--alias",
            self._alias,
            "--host",
            HOST,
            "--port",
            str(PORT),
            "--api-key-file",
            "/dev/stdin",
            "--offline",
            "--no-agent",
            "--no-ui",
            "--no-slots",
            "--no-mmproj",
            "--no-cors-credentials",
            "--cors-origins",
            f"http://{HOST}:{PORT}",
            "--no-cache-prompt",
            "--cache-ram",
            "0",
            "--no-context-shift",
            "--parallel",
            "1",
            "--ctx-size",
            str(CONTEXT),
            "--batch-size",
            "256",
            "--ubatch-size",
            "128",
            "--threads",
            "3",
            "--threads-batch",
            "4",
            "--threads-http",
            "3",
            "--timeout",
            "15",
            "--reasoning",
            "off",
            "--no-warmup",
            "--lazy-mode",
            "on",
            "--load-mode",
            "mmap",
            "--log-disable",
        ]
        if self.path.stat().st_size > 4 * 1024**3:
            # Keep large weights file-backed on a 16 GiB unified-memory host.
            args += [
                "--device",
                "none",
                "--gpu-layers",
                "0",
                "--no-kv-offload",
                "--no-op-offload",
                "--fit",
                "off",
                "--no-repack",
            ]
        self.process = subprocess.Popen(
            args,
            env=ENV,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with self.process.stdin as pipe:
            pipe.write((self._key + "\n").encode())

    def alive(self):
        return not self._stop.is_set() and self.process is not None and self.process.poll() is None

    def healthy(self):
        if not self.alive():
            return False
        conn = http.client.HTTPConnection(HOST, PORT, timeout=0.45)
        try:
            conn.request("GET", "/v1/models", headers={"Authorization": "Bearer " + self._key})
            reply = conn.getresponse()
            if reply.status != 200:
                return False
            models = decode(reply.read(16384))["data"]
            return len(models) == 1 and models[0]["id"] == self._alias and self.alive()
        except ERRORS:
            return False
        finally:
            conn.close()

    def complete(self, request, cancel, timeout):
        started = time.monotonic()
        deadline = started + timeout
        if not self.alive() or cancel.is_set() or not 1 <= request.max_tokens <= 160:
            raise OSError("Not available")
        body = json.dumps(
            {
                "model": self._alias,
                "temperature": 0,
                "seed": 42,
                "max_tokens": request.max_tokens,
                "stream": True,
                "cache_prompt": False,
                "messages": [
                    {"role": "system", "content": request.instruction},
                    {"role": "user", "content": json.dumps(request.data, ensure_ascii=False)},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "Result", "strict": True, "schema": request.schema},
                },
            },
            ensure_ascii=False,
        ).encode()
        if len(body) > 16384:
            raise ValueError("Request budget exceeded")
        conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
        try:
            conn.connect()
            with interruptible(conn.sock, [cancel, self._stop], deadline):
                if not self.alive() or cancel.is_set():
                    raise OSError("Cancelled")
                conn.request(
                    "POST",
                    "/v1/chat/completions",
                    body,
                    {"Authorization": "Bearer " + self._key, "Content-Type": "application/json"},
                )
                response = conn.getresponse()
                if response.status != 200 or response.headers.get_content_type() != "text/event-stream":
                    raise ValueError("Provider unavailable")
                result = _sse(response, self._alias, started)
                if cancel.is_set() or not self.alive() or time.monotonic() >= deadline:
                    raise OSError("Cancelled")
                return result
        finally:
            conn.close()

    def stop(self):
        self._stop.set()
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)


PROVIDERS: dict[str, type[Provider]] = {"llama.cpp": LlamaCpp}
