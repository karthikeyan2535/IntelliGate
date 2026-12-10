"""Render/container health probe."""
import os
import urllib.request

request = urllib.request.Request(f"http://127.0.0.1:{os.environ.get('PORT', '10000')}/health")
try:
    with urllib.request.urlopen(request, timeout=4) as response:
        raise SystemExit(0 if response.status == 200 else 1)
except Exception:
    raise SystemExit(1)
