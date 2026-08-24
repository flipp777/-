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
    password: str = ''  # API secret (server.auth.user/pass)
    socks_port: int = 0  # local SOCKS5 proxy port (0 = not proxied here)
    flag: str = ''     # unused legacy field, kept for stored-data compatibility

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
