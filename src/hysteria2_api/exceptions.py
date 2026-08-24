# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later


class Hysteria2Error(Exception):
    """Base error for the hysteria2 API client."""


class Hysteria2AuthError(Hysteria2Error):
    """Wrong API credentials."""


class Hysteria2ConnectionError(Hysteria2Error):
    """Server unreachable / network problem."""
