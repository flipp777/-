# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Parsing of hysteria2:// share links.

Format (community standard):
    hysteria2://password@host:port?sni=...&insecure=1#name
The password may also be percent-encoded; params are optional.
"""

import base64
import json
from urllib.parse import unquote, urlparse, parse_qs


class LinkError(ValueError):
    """Raised when a share link cannot be parsed."""


def parse_hysteria2_link(link: str) -> dict:
    """Return dict(name, host, port, password, sni, insecure)."""
    link = (link or '').strip()
    if not link.lower().startswith(('hysteria2://', 'hy2://')):
        raise LinkError('Not a hysteria2 link')
    try:
        u = urlparse(link)
    except ValueError as exc:
        raise LinkError(f'Bad URL: {exc}') from exc
    host = u.hostname
    if not host:
        raise LinkError('Missing host in link')
    password = unquote(u.username or '')
    q = {k.lower(): v[-1] for k, v in parse_qs(u.query).items()}
    return {
        'name': unquote(u.fragment) or None,
        'host': host,
        # default hysteria2 port is 443
        'port': u.port or int(q.get('port', 443)),
        'password': password,
        'sni': q.get('sni'),
        'insecure': q.get('insecure') in ('1', 'true'),
    }
