"""
SIM7600-Simulator für Tests ohne Hardware.

- AT-Schnittstelle per TCP (Port 7000) – die Engine verbindet sich mit
  MODEM_PORT=socket://modem-sim:7000
- Steuerung per HTTP (Port 7001):
    POST /call?number=+491701234567   eingehenden Anruf simulieren
    GET  /log                         empfangene AT-Befehle (JSON)
    POST /reset                       Log leeren
- SIM verlangt anfangs die PIN 1234 (AT+CPIN? -> SIM PIN)
"""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

state = {"pin_ok": False, "log": [], "conn": None}
lock = threading.Lock()


def send(text):
    with lock:
        conn = state["conn"]
    if conn:
        conn.sendall(text.encode())


def respond(cmd):
    c = cmd.strip().upper()
    if c == "AT+CPIN?":
        return "\r\n+CPIN: READY\r\n\r\nOK\r\n" if state["pin_ok"] else "\r\n+CPIN: SIM PIN\r\n\r\nOK\r\n"
    if c.startswith("AT+CPIN="):
        if '"1234"' in c:
            state["pin_ok"] = True
            return "\r\nOK\r\n"
        return "\r\n+CME ERROR: incorrect password\r\n"
    if c == "AT+CREG?":
        return "\r\n+CREG: 0,1\r\n\r\nOK\r\n" if state["pin_ok"] else "\r\n+CREG: 0,2\r\n\r\nOK\r\n"
    if c == "AT+CSQ":
        return "\r\n+CSQ: 18,99\r\n\r\nOK\r\n"
    if c == "AT+COPS?":
        return '\r\n+COPS: 0,0,"Telekom.de",7\r\n\r\nOK\r\n'
    if c == "AT+CHUP":
        return "\r\nOK\r\n\r\nNO CARRIER\r\n"
    return "\r\nOK\r\n"


def at_server():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", 7000))
    srv.listen(1)
    while True:
        conn, _ = srv.accept()
        with lock:
            state["conn"] = conn
        buf = b""
        try:
            while True:
                data = conn.recv(1024)
                if not data:
                    break
                buf += data
                while b"\r" in buf:
                    line, buf = buf.split(b"\r", 1)
                    cmd = line.decode(errors="ignore").strip()
                    if not cmd:
                        continue
                    with lock:
                        state["log"].append(cmd)
                    print(f"<< {cmd}", flush=True)
                    conn.sendall(respond(cmd).encode())
        except OSError:
            pass
        with lock:
            state["conn"] = None


class Control(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/log"):
            with lock:
                return self._json({"log": list(state["log"]), "connected": state["conn"] is not None})
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        url = urlparse(self.path)
        if url.path == "/call":
            number = parse_qs(url.query).get("number", [""])[0]
            send(f'\r\nRING\r\n\r\n+CLIP: "{number}",145,,,,0\r\n')
            return self._json({"ok": True})
        if url.path == "/reset":
            with lock:
                state["log"].clear()
            return self._json({"ok": True})
        self._json({"error": "not found"}, 404)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    threading.Thread(target=at_server, daemon=True).start()
    print("Modem-Simulator: AT auf :7000, Steuerung auf :7001", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 7001), Control).serve_forever()
