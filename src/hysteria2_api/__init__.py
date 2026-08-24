# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Minimal client for the Hysteria2 Traffic Stats / Online IP API."""

from .client import Hysteria2Client
from .exceptions import (
    Hysteria2Error,
    Hysteria2AuthError,
    Hysteria2ConnectionError,
)
from .models import Server, TrafficStats

__all__ = [
    'Hysteria2Client',
    'Hysteria2Error',
    'Hysteria2AuthError',
    'Hysteria2ConnectionError',
    'Server',
    'TrafficStats',
]
