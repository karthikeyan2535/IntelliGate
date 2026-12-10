import http.client
import socket

connection = http.client.HTTPConnection("localhost", timeout=4)
connection.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
connection.sock.settimeout(4)
connection.sock.connect("/run/runner/runner.sock")
connection.request("GET", "/ready")
raise SystemExit(0 if connection.getresponse().status == 200 else 1)
