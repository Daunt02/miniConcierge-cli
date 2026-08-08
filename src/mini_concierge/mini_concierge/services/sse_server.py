"""Server-Sent Events (SSE) stream server.

Provides /api/cli/stream to stream lines appended to ledger.json (Item 14).
"""
from __future__ import annotations
import os
import json
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
import threading

class SSEHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/api/cli/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            
            # Read from ledger.json
            ledger_path = "miniHDC_vault/ledger.json"
            last_idx = 0
            
            try:
                while True:
                    if os.path.exists(ledger_path):
                        try:
                            with open(ledger_path, "r") as f:
                                data = json.load(f)
                            if len(data) > last_idx:
                                for i in range(last_idx, len(data)):
                                    record = data[i]
                                    event_data = {
                                        "timestamp": record.get("entry", {}).get("timestamp", ""),
                                        "event_type": record.get("entry", {}).get("type", "EVENT"),
                                        "provenance": record.get("provenance", "E"),
                                        "payload": record.get("entry", {})
                                    }
                                    self.wfile.write(f"data: {json.dumps(event_data)}\n\n".encode("utf-8"))
                                    self.wfile.flush()
                                last_idx = len(data)
                        except Exception:
                            pass
                    time.sleep(1.0)
            except (ConnectionError, BrokenPipeError):
                pass
        else:
            self.send_error(404, "Not Found")

def start_sse_server(port: int = 5001) -> threading.Thread:
    server = HTTPServer(("localhost", port), SSEHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread
