# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Real tunnel connection management.

Spawns/stops the `hysteria` client binary with a generated per-server
config. The client exposes a local SOCKS5 proxy (and an HTTP proxy);
the traffic stats API of the remote server is used to verify liveness.
"""

import json
import os
import shutil
import subprocess

from .hysteria2_api.models import Server
from . import server_config


class ConnectionError(Exception):
    """Raised when the tunnel client cannot be started."""


def find_hysteria_binary():
    """Locate the hysteria client binary, or return None."""
    for name in ('hysteria', 'hysteria2'):
        path = shutil.which(name)
        if path:
            return path
    # Common install locations outside PATH (e.g. inside Flatpak).
    for candidate in (
            '/app/bin/hysteria',
            '/usr/local/bin/hysteria',
            os.path.expanduser('~/.local/bin/hysteria')):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def build_client_config(server: Server, socks_port: int) -> dict:
    """Build a hysteria2 client config dict for `server`.

    https://v2.hysteria.network/docs/users/Client/
    """
    cfg = {
        'server': f'{server.host}:{server.server_port}',
        'auth': server.tunnel_password,
        'socks5': {
            'listen': f'127.0.0.1:{socks_port}',
        },
        'http': {
            'listen': f'127.0.0.1:{socks_port + 1}',
        },
        'tls': {
            'sni': server.host,
        },
    }
    return cfg


class TunnelConnection:
    """Owns the lifecycle of one running hysteria client process."""

    def __init__(self, server: Server, socks_port: int = 1080):
        self._server = server
        self._socks_port = int(socks_port)
        self._proc: subprocess.Popen | None = None
        self._log_tail: list[str] = []

    @property
    def server(self):
        return self._server

    @property
    def socks_port(self):
        return self._socks_port

    @property
    def http_port(self):
        return self._socks_port + 1

    @property
    def log_tail(self):
        """Last few lines of the client's stderr, for error reporting."""
        return list(self._log_tail)

    def start(self, timeout: float = 8.0):
        """Start the client; raise ConnectionError if it fails to run."""
        binary = find_hysteria_binary()
        if not binary:
            raise ConnectionError(
                'hysteria client binary not found — install it or '
                'bundle it in the Flatpak')

        cfg_path = self._write_config()
        cmd = [binary, 'client', '-c', cfg_path, '--disable-update-check']
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
        except OSError as exc:
            raise ConnectionError(f'failed to launch {binary}: {exc}') from exc
        return self._wait_ready(timeout)

    def _wait_ready(self, timeout: float) -> bool:
        """Wait until the process stays alive past startup.

        A misconfigured client exits within a second or two; a healthy
        one keeps running. Returns True if still alive after the wait.
        """
        import time
        proc = self._proc
        if proc is None:
            return False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rc = proc.poll()
            if rc is not None:
                self._drain_log()
                return False
            time.sleep(0.25)
        self._drain_log()
        return True

    def _drain_log(self):
        try:
            stderr = self._proc.stderr if self._proc else None
            if stderr and not stderr.closed:
                data = stderr.read() or ''
                self._log_tail = [
                    line for line in data.splitlines() if line.strip()][-20:]
        except Exception:
            pass

    def stop(self):
        """Terminate the client process; safe to call repeatedly."""
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        except Exception:
            pass
        self._remove_config()

    # -- config file ---------------------------------------------------------

    def _write_config(self) -> str:
        # Use the server's stored JSON config if the user has one;
        # otherwise generate (and persist) a default from the Server data.
        cfg = server_config.load_server_config(self._server)
        path = os.path.join(
            '/tmp', f'vpn-hysteria-{os.getpid()}-{id(self)}.json')
        with open(path, 'w') as fh:
            json.dump(cfg, fh, indent=2)
        os.chmod(path, 0o600)
        self._cfg_path = path
        return path

    def _remove_config(self):
        try:
            os.unlink(self._cfg_path)
        except (OSError, AttributeError):
            pass
