"""The AMI client against a tiny fake Asterisk manager."""

from __future__ import annotations

import socket
import threading

import pytest

from irisrf.ami import Ami, AmiError


def fake_manager(secret="pw"):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    got: list[str] = []

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            with c:
                c.sendall(b"Asterisk Call Manager/7.0.3\r\n")
                buf = b""
                while b"\r\n\r\n" not in buf:
                    buf += c.recv(1000)
                login = buf.decode()
                got.append(login)
                if f"Secret: {secret}" not in login:
                    c.sendall(b"Response: Error\r\nMessage: Authentication failed\r\n\r\n")
                    continue
                c.sendall(b"Response: Success\r\nMessage: Authentication accepted\r\n\r\n")
                buf = b""
                while b"Logoff" not in buf:
                    buf += c.recv(1000)
                got.append(buf.decode())
                c.sendall(b"Response: Success\r\nOutput: ok\r\n\r\nResponse: Goodbye\r\n\r\n")
    threading.Thread(target=serve, daemon=True).start()
    return srv, got


def test_localplay():
    srv, got = fake_manager()
    Ami("127.0.0.1", srv.getsockname()[1], "irisrf", "pw").localplay("1999", "/irisrf/play/reply")
    assert "Username: irisrf" in got[0]
    assert "Command: rpt localplay 1999 /irisrf/play/reply" in got[1]
    srv.close()


def test_bad_secret_and_injection():
    srv, _ = fake_manager()
    ami = Ami("127.0.0.1", srv.getsockname()[1], "irisrf", "wrong")
    with pytest.raises(AmiError):
        ami.command("core show version")
    with pytest.raises(AmiError):
        ami.command("x\r\nAction: Originate")
    srv.close()
