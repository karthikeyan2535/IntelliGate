"""Private Unix-socket runner. Standard library only; never receives secrets."""
import json
import os
import selectors
import signal
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

SOCKET = os.environ.get("RUNNER_SOCKET", "/run/runner/runner.sock")
GUARD = os.environ.get("RUNNER_GUARD", "/usr/local/bin/guard")
WORK_ROOT = os.environ.get("RUNNER_WORK_ROOT", "/work")
PYTHON = os.environ.get("RUNNER_PYTHON", "/usr/local/bin/python")
MAX_BODY = 1_048_576
MAX_OUTPUT = 32_768  # Combined stdout/stderr bytes, enforced while reading.
JOB_SECONDS = 30
SLOT = threading.BoundedSemaphore(1)


def run_process(command, directory, stdin=b"", timeout=3):
    start = time.monotonic()
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8",
           "HOME": directory, "TMPDIR": directory}
    out, err = bytearray(), bytearray()
    reason = None
    # No preexec_fn: the standalone guard installs restrictions before exec.
    proc = subprocess.Popen([GUARD, directory, *command], cwd=directory, env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            start_new_session=True, close_fds=True)
    try:
        with selectors.DefaultSelector() as selector:
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                os.set_blocking(stream.fileno(), False)
            selector.register(proc.stdout, selectors.EVENT_READ, out)
            selector.register(proc.stderr, selectors.EVENT_READ, err)
            if stdin:
                selector.register(proc.stdin, selectors.EVENT_WRITE, None)
            else:
                proc.stdin.close()
            offset = 0
            while selector.get_map():
                remaining = timeout - (time.monotonic() - start)
                if remaining <= 0:
                    reason = "time_limit_exceeded"
                    break
                for key, _ in selector.select(min(remaining, .05)):
                    if key.data is None:
                        try:
                            offset += os.write(key.fd, stdin[offset:offset + 4096])
                        except BrokenPipeError:
                            offset = len(stdin)
                        if offset == len(stdin):
                            selector.unregister(key.fileobj)
                            key.fileobj.close()
                    else:
                        chunk = os.read(key.fd, 4096)
                        if not chunk:
                            selector.unregister(key.fileobj)
                        else:
                            available = MAX_OUTPUT - len(out) - len(err)
                            key.data.extend(chunk[:available])
                            if len(chunk) > available:
                                reason = "output_limit_exceeded"
                                break
                if reason:
                    break
            if reason is None:
                try:
                    proc.wait(timeout=max(.001, timeout - (time.monotonic() - start)))
                except subprocess.TimeoutExpired:
                    reason = "time_limit_exceeded"
    finally:
        # Always kill the group, even when the original parent has exited.
        # The guard denies setsid/setpgid, so descendants cannot detach.
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            stream.close()
    return {"status": reason or ("accepted" if proc.returncode == 0 else "runtime_error"),
            "stdout": out.decode("utf-8", "replace"), "stderr": err.decode("utf-8", "replace"),
            "latency_ms": int((time.monotonic() - start) * 1000), "returncode": proc.returncode}


def validate(data):
    if not isinstance(data, dict) or data.get("language") not in {"python", "cpp", "java"}:
        raise ValueError("Unsupported language")
    code, cases = data.get("code"), data.get("test_cases")
    if not isinstance(code, str) or not 1 <= len(code) <= 100_000:
        raise ValueError("Invalid source size")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 25:
        raise ValueError("Invalid test count")
    for case in cases:
        if not isinstance(case, dict) or any(not isinstance(case.get(k), str) or len(case[k]) > 65536 for k in ("input", "expected")):
            raise ValueError("Invalid test case")
    timeout = data.get("timeout_sec", 3)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 3:
        raise ValueError("Invalid timeout")
    return data


def normalize(text):
    return "\n".join(line.rstrip() for line in text.strip().splitlines())


def execute(data):
    validate(data)
    deadline = time.monotonic() + JOB_SECONDS
    results = []
    response = {"status": "accepted", "passed_count": 0, "total_count": len(data["test_cases"]),
                "results": results, "compilation_output": None, "runtime_stdout": None,
                "runtime_stderr": None, "error_message": None, "peak_latency_ms": 0}
    with tempfile.TemporaryDirectory(prefix="job-", dir=WORK_ROOT) as directory:
        language = data["language"]
        source = {"python": "solution.py", "cpp": "solution.cpp", "java": "Main.java"}[language]
        Path(directory, source).write_text(data["code"], encoding="utf-8")
        commands = {"python": [PYTHON, "-I", "solution.py"],
                    "cpp": [str(Path(directory, "solution"))],
                    "java": ["java", "-XX:ActiveProcessorCount=1", "-Xmx128m", "-XX:ReservedCodeCacheSize=32m", "-XX:-UsePerfData", "-Djava.io.tmpdir=" + directory, "-cp", directory, "Main"]}
        if language != "python":
            compile_command = (["g++", "-O2", "-std=c++17", "solution.cpp", "-o", "solution"]
                               if language == "cpp" else ["javac", "-J-Xmx128m", "-J-XX:ActiveProcessorCount=1", "-J-XX:-UsePerfData", "Main.java"])
            compiled = run_process(compile_command, directory, timeout=min(15, deadline - time.monotonic()))
            if compiled["status"] != "accepted":
                response.update(status="compilation_error", compilation_output=compiled["stdout"] + compiled["stderr"],
                                error_message=compiled["status"])
                return response
        output_left = MAX_OUTPUT
        for index, case in enumerate(data["test_cases"], 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                response.update(status="time_limit_exceeded", error_message="Job deadline reached")
                break
            executed = run_process(commands[language], directory, case["input"].encode(),
                                   min(data.get("timeout_sec", 3), remaining))
            actual = executed["stdout"][:output_left]
            output_left -= len(actual)
            stderr = executed["stderr"][:output_left]
            output_left -= len(stderr)
            status = executed["status"]
            if status == "accepted" and normalize(actual) != normalize(case["expected"]):
                status = "wrong_answer"
            passed = status == "accepted"
            response["passed_count"] += int(passed)
            response["peak_latency_ms"] = max(response["peak_latency_ms"], executed["latency_ms"])
            response.update(runtime_stdout=actual, runtime_stderr=stderr)
            results.append({"test_case_index": index, "passed": passed, "status": status,
                            "input_data": case["input"], "expected_output": case["expected"],
                            "actual_output": actual, "execution_time_ms": executed["latency_ms"],
                            "error_message": None if passed else status})
            if not passed:
                response["status"] = status
                response["error_message"] = status
                if status != "wrong_answer":
                    break
            if output_left <= 0:
                response.update(status="output_limit_exceeded", error_message="Job output limit reached")
                break
    return response


def isolation_ready():
    try:
        with tempfile.TemporaryDirectory(dir=WORK_ROOT) as directory:
            return run_process(["/usr/bin/true"], directory, timeout=2)["status"] == "accepted"
    except Exception:
        return False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never log source, input, or response bodies.

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def reply(self, code, value):
        body = json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/ready":
            return self.reply(404, {"detail": "Not found"})
        ready = isolation_ready()
        self.reply(200 if ready else 503, {"ready": ready})

    def do_POST(self):
        if self.path != "/execute":
            return self.reply(404, {"detail": "Not found"})
        if not SLOT.acquire(blocking=False):
            return self.reply(429, {"detail": "Runner busy"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY or self.headers.get("Transfer-Encoding"):
                return self.reply(413, {"detail": "Invalid body size"})
            body = self.rfile.read(size)
            if len(body) != size:
                return self.reply(400, {"detail": "Incomplete body"})
            data = validate(json.loads(body))
            if not isolation_ready():
                return self.reply(503, {"detail": "Isolation unavailable"})
            self.reply(200, execute(data))
        except (ValueError, TypeError):
            self.reply(422, {"detail": "Invalid execution request"})
        except Exception:
            self.reply(503, {"detail": "Runner unavailable"})
        finally:
            SLOT.release()


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    request_queue_size = 4


if __name__ == "__main__":
    if os.getuid() == 0 or not isolation_ready():
        raise SystemExit("Runner requires non-root execution and Landlock ABI >= 3 with seccomp")
    Path(SOCKET).unlink(missing_ok=True)
    os.umask(0o007)
    with Server(SOCKET, Handler) as server:
        os.chmod(SOCKET, 0o660)
        server.serve_forever()
