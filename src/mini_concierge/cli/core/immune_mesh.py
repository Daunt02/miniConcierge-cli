"""
ImmuneMesh Cryptographic Gossip Network - Implements UDP peer-to-peer threat propagation.
Allows instances to share and replicate validation threat hashes to block attacks globally.
"""
from __future__ import annotations

import json
import socket
import threading


class ImmuneMesh:
    def __init__(self, host: str = "127.0.0.1", port: int = 50005, peers: list[str] | None = None) -> None:
        self.host = host
        self.port = port
        self.peers = peers or ["127.0.0.1:50005"]
        self.blocked_signatures: set[str] = set()
        self.lock = threading.Lock()
        self.running = False
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None

    def start_gossip_receiver(self) -> None:
        """Starts the background UDP listener thread."""
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Allow port reuse for local simulation testing
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self._socket.bind((self.host, self.port))
            if self.port == 0:
                self.port = self._socket.getsockname()[1]
        except Exception:
            # Bind to dynamic/any available port if default is bound
            self._socket.bind((self.host, 0))
            self.port = self._socket.getsockname()[1]


        self.running = True
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.running = False
        if self._socket:
            self._socket.close()

    def _listen_loop(self) -> None:
        while self.running:
            try:
                sock = self._socket
                if sock is None:
                    break
                data, addr = sock.recvfrom(2048)
                payload = json.loads(data.decode("utf-8"))
                threat_hash = payload.get("threat_hash")
                if threat_hash:
                    with self.lock:
                        self.blocked_signatures.add(threat_hash)
            except Exception:
                break

    def broadcast_threat(self, threat_hash: str) -> None:
        """Broadcasts a threat signature hash to all registered peers."""
        with self.lock:
            self.blocked_signatures.add(threat_hash)

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        payload = json.dumps({"threat_hash": threat_hash}).encode("utf-8")

        for peer in self.peers:
            try:
                peer_host, peer_port = peer.split(":")
                sock.sendto(payload, (peer_host, int(peer_port)))
            except Exception:
                pass
        sock.close()

    def is_blocked(self, threat_hash: str) -> bool:
        """Returns True if the threat signature hash is currently blocked by the Immune Mesh."""
        with self.lock:
            return threat_hash in self.blocked_signatures
