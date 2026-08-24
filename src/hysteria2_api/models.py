# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import dataclass, field
import time


@dataclass(frozen=True)
class Server:
    """A Hysteria2 server entry shown in the server picker."""

    id: str
    name: str          # display name, e.g. 'Frankfurt, Germany'
    host: str          # hostname or IP of the hysteria2 server
    api_port: int      # trafficStats API port
    username: str = ''
    password: str = ''  # API secret / hysteria2 auth password
    socks_port: int = 0  # local SOCKS5 proxy port (0 = auto)
    server_port: int = 443  # hysteria2 QUIC tunnel port
    sni: str = ''      # TLS SNI (empty = use host)
    insecure: bool = False  # skip TLS verification
    obfs: str = ''     # obfuscation mode ('' = none, 'salamander' = ...)
    obfs_password: str = ''  # obfuscation password
    flag: str = ''     # unused legacy field, kept for stored-data compatibility

    @property
    def tunnel_password(self):
        """Password used by the hysteria2 tunnel itself."""
        return self.password

    @property
    def label(self):
        return self.name


@dataclass
class TrafficStats:
    """Per-user traffic counters returned by GET /traffic."""

    tx: int = 0
    rx: int = 0
    updated_at: float = field(default_factory=time.time)

    @property
    def total(self):
        return self.tx + self.rx

    @classmethod
    def from_dict(cls, d):
        return cls(tx=int(d.get('tx', 0)), rx=int(d.get('rx', 0)))
