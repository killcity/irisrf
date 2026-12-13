"""Asterisk Manager Interface (AMI): run CLI commands on the node, e.g. ``rpt localplay <node> <file>``.

Give IrisRF its own manager.conf user, allowed from 127.0.0.1 only, with ``read = command`` / ``write = command``.
"""

from __future__ import annotations

import socket


class AmiError(RuntimeError):
    pass


class Ami:
    def __init__(self, host: str, port: int, user: str, secret: str, timeout: float = 5.0):
        self.host, self.port, self.user, self.secret, self.timeout = host, port, user, secret, timeout

    def command(self, cmd: str) -> str:
        """Log in, run one CLI command, log off. Returns the raw response text."""
        if any(c in cmd for c in "\r\n"):
            raise AmiError("bad command")
        with socket.create_connection((self.host, self.port), self.timeout) as s:
            s.settimeout(self.timeout)
            s.recv(200)  # banner
            s.sendall(f"Action: Login\r\nUsername: {self.user}\r\nSecret: {self.secret}\r\nEvents: off\r\n\r\n".encode())
            r = b""
            while b"\r\n\r\n" not in r:
                chunk = s.recv(1000)
                if not chunk:
                    break
                r += chunk
            if b"Success" not in r:
                raise AmiError("manager login refused")
            s.sendall(f"Action: Command\r\nCommand: {cmd}\r\n\r\nAction: Logoff\r\n\r\n".encode())
            out = b""
            try:
                while True:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    out += chunk
            except OSError:
                pass
        return out.decode(errors="replace")

    def localplay(self, node: str, path_without_ext: str) -> None:
        self.command(f"rpt localplay {node} {path_without_ext}")
