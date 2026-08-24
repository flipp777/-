# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

"""HTTP client for the Hysteria2 built-in Traffic Stats API.

See https://v2.hysteria.network/docs/advanced/traffic-stats/
"""

import base64
import json
from urllib import error, request

from .exceptions import (
    Hysteria2AuthError,
    Hysteria2ConnectionError,
    Hysteria2Error,
)
from .models import TrafficStats


class Hysteria2Client:
    """Queries the traffic stats endpoint of a Hysteria2 server.

    The API is a single GET /traffic with HTTP Basic auth
    (user = server username, password = API secret).
    """

    def __init__(self, host, api_port=9999, username='', password='',
                 timeout=5.0, tls=True):
        self.host = host
        self.api_port = int(api_port)
        self.username = username
        self.password = password
        self.timeout = float(timeout)
        scheme = 'https' if tls else 'http'
        self.base_url = f'{scheme}://{host}:{self.api_port}'

    # -- public API ---------------------------------------------------------

    def get_traffic(self) -> TrafficStats:
        data = self._get_json('/traffic')
        return TrafficStats.from_dict(data)

    def check_alive(self) -> bool:
        """True if the API answers (any status)."""
        try:
            self._request('/traffic')
            return True
        except Hysteria2Error:
            return False

    # -- internals ----------------------------------------------------------

    def _auth_header(self):
        token = base64.b64encode(
            f'{self.username}:{self.password}'.encode()).decode()
        return {'Authorization': f'Basic {token}'}

    def _get_json(self, path):
        raw = self._request(path)
        try:
            return json.loads(raw.decode('utf-8'))
        except (ValueError, UnicodeDecodeError) as exc:
            raise Hysteria2ConnectionError(
                f'malformed response from {self.base_url}: {exc}') from exc

    def _request(self, path):
        req = request.Request(
            self.base_url + path, headers=self._auth_header())
        try:
            with request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read()
        except error.HTTPError as exc:
            if exc.code in (401, 403):
                raise Hysteria2AuthError(
                    f'{self.base_url}: auth failed ({exc.code})') from exc
            raise Hysteria2ConnectionError(
                f'{self.base_url}{path}: HTTP {exc.code}') from exc
        except (error.URLError, OSError, TimeoutError) as exc:
            raise Hysteria2ConnectionError(
                f'{self.base_url}{path}: {exc}') from exc
