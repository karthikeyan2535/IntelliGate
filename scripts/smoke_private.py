"""Safe live smoke checks for the public core deployment."""
import json
import os
import sys
import urllib.error
import urllib.request


def request(base, path, data=None):
    headers = {"Content-Type": "application/json"}
    payload = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(base + path, data=payload, headers=headers,
                                 method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def main():
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        raise SystemExit("Usage: python3 scripts/smoke_private.py https://your-domain")
    base = sys.argv[1].rstrip("/")
    assert request(base, "/api/health")[0] == 200, "Health failed"
    assert request(base, "/api/ready")[0] == 200, "Readiness failed"
    assert request(base, "/api/v1/coding/benchmarks/run")[0] == 404, "Unused endpoint exposed"
    path = "/api/v1/coding/verify"
    harmless = {"language": "python", "code": "print(2 + 2)",
                "test_cases": [{"input": "", "expected": "4"}]}
    status, result = request(base, path, harmless)
    assert status == 200 and result["status"] == "accepted", "Harmless program failed"
    malicious = {"language": "python", "code": (
        "import socket\n"
        "try:\n socket.socket()\n network = 'OPEN'\n"
        "except OSError:\n network = 'BLOCKED'\n"
        "try:\n open('/proc/self/environ','rb').read()\n filesystem = 'OPEN'\n"
        "except OSError:\n filesystem = 'BLOCKED'\n"
        "print(network, filesystem)\n"
    ), "test_cases": [{"input": "", "expected": "BLOCKED BLOCKED"}]}
    status, result = request(base, path, malicious)
    assert status == 200 and result["status"] == "accepted", "Isolation test failed"
    assert result["runtime_stdout"].strip() == "BLOCKED BLOCKED", "Isolation was bypassed"
    timeout = {"language": "python", "code": "import time\ntime.sleep(10)",
               "test_cases": [{"input": "", "expected": ""}]}
    status, result = request(base, path, timeout)
    assert status == 200 and result["status"] == "time_limit_exceeded", "Timeout failed"
    print("PASS: health, readiness, disabled endpoint, harmless code, isolation, timeout")


if __name__ == "__main__":
    main()
