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
from datetime import datetime

from .hysteria2_api.models import Server
from . import server_config


class ConnectionError(Exception):
    """Raised when the tunnel client cannot be started."""


def get_log_path() -> str:
    """Path of the verbose connection log file."""
    base = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser(
        '~/.config')
    return os.path.join(base, 'vpn', 'connection.log')


class _Logger:
    """Appends client output to the log file when verbose mode is on."""

    def __init__(self):
        self._fh = None

    @property
    def active(self) -> bool:
        from .servers import get_verbose_logging
        return get_verbose_logging()

    def open(self):
        if not self.active:
            return
        path = get_log_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._fh = open(path, 'a')
        self.write(f'=== connection started at '
                   f'{datetime.now().isoformat(timespec="seconds")} ===')

    def write(self, text: str):
        if self._fh is None:
            return
        try:
            self._fh.write(text.rstrip('\n') + '\n')
            self._fh.flush()
        except OSError:
            pass

    def close(self):
        if self._fh is not None:
            try:
                self.write('=== connection ended ===\n')
                self._fh.close()
            except OSError:
                pass
            self._fh = None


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
    sni = server.sni or server.host
    tls: dict = {'sni': sni}
    if server.insecure:
        tls['insecure'] = True
    cfg = {
        'server': f'{server.host}:{server.server_port}',
        'auth': server.tunnel_password,
        'socks5': {
            'listen': f'127.0.0.1:{socks_port}',
        },
        'http': {
            'listen': f'127.0.0.1:{socks_port + 1}',
        },
        'tls': tls,
    }
    if server.obfs and server.obfs.lower() == 'salamander':
        cfg['obfs'] = {
            'type': 'salamander',
            'salamander': {
                'password': server.obfs_password,
            },
        }
    return cfg


class TunnelConnection:
    """Owns the lifecycle of one running hysteria client process."""

    @property
    def stop_requested(self) -> bool:
        return self._stop_requested

    def __init__(self, server: Server, socks_port: int = 1080):
        self._server = server
        self._socks_port = int(socks_port)
        self._proc: subprocess.Popen | None = None
        self._stop_requested = False
        self._log_tail: list[str] = []
        self._logger = _Logger()
        self._stderr_fh = None  # raw stderr capture when logging verbose

    @property
    def log_path(self) -> str:
        return get_log_path()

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

        verbose = self._logger.active
        self._logger.open()
        cfg_path = self._write_config()
        cmd = [binary, 'client', '-c', cfg_path, '--disable-update-check']
        if verbose:
            # Full debug output from the hysteria client.
            cmd.append('-l')
            cmd.append('debug')

        if verbose:
            # Capture stderr to the log file while the process runs.
            self._logger.write(f'$ {" ".join(cmd)}')
            self._stderr_fh = open(get_log_path(), 'a')
            stderr_target = self._stderr_fh
            stdout_target = self._stderr_fh
        else:
            stderr_target = subprocess.PIPE
            stdout_target = subprocess.DEVNULL

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=stdout_target,
                stderr=stderr_target,
                text=True,
            )
        except OSError as exc:
            self._close_log()
            raise ConnectionError(f'failed to launch {binary}: {exc}') from exc
        if self._stop_requested:
            # stop() was called while we were launching: kill right away.
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                pass
            self._proc = None
            self._remove_config()
            self._close_log()
            return False
        return self._wait_ready(timeout)

    def _close_log(self):
        try:
            if self._stderr_fh is not None and not self._stderr_fh.closed:
                self._stderr_fh.close()
        except OSError:
            pass
        self._stderr_fh = None
        self._logger.close()

    def _wait_ready(self, timeout: float) -> bool:
        """Wait until the process stays alive past startup.

        A misconfigured client exits within a second or two; a healthy
        one keeps running. Returns True if still alive after the wait.
        Aborts as soon as stop() is requested.
        """
        import time
        proc = self._proc
        if proc is None:
            return False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._stop_requested:
                return False
            rc = proc.poll()
            if rc is not None:
                # Process exited: read() is safe now (EOF is reachable).
                self._drain_log()
                return False
            time.sleep(0.25)
        if self._stop_requested:
            return False
        return True

    def _drain_log(self):
        """Read remaining stderr without blocking.

        Only called after the process exited; reading from a live
        process's PIPE would block forever once the 64K buffer fills.
        In verbose mode stderr goes to the log file instead of a pipe,
        so fall back to reading the tail of that file.
        """
        lines = []
        try:
            stderr = self._proc.stderr if self._proc else None
            if stderr and not stderr.closed:
                data = stderr.read() or ''
                lines = [line for line in data.splitlines() if line.strip()]
        except Exception:
            pass
        if not lines and self._stderr_fh is not None:
            # Verbose mode: client output was written to the log file.
            try:
                self._stderr_fh.flush()
                with open(get_log_path(), 'r', errors='replace') as fh:
                    lines = [l for l in
                             (fh.read() or '').splitlines() if l.strip()]
            except Exception:
                pass
        if lines:
            self._log_tail = lines[-20:]

    def stop(self):
        """Terminate the client process; safe to call repeatedly.

        Also flags a start() still in progress: once the process appears
        it is terminated immediately, so closing the app while connecting
        never leaves an orphaned tunnel holding the ports.
        """
        self._stop_requested = True
        proc, self._proc = self._proc, None
        if proc is None:
            self._close_log()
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
        self._close_log()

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
