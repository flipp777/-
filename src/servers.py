# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Server storage: built-in defaults + user servers persisted in GSettings."""

import uuid

from gettext import gettext as _

from gi.repository import Gio, GLib

from .hysteria2_api.models import Server

SETTINGS_SCHEMA = 'ru.dlos.Vpn'

SERVERS_VARIANT_TYPE = 'a(ssssssii)'

# Shipped defaults, always available.
BUILTIN_SERVERS = [
    Server(
        id='us-aia',
        name='Aia, United States',
        host='us.example.net',
        api_port=9999,
        username='api',
        password='changeme',
    ),
    Server(
        id='de-fra',
        name='Frankfurt, Germany',
        host='de.example.net',
        api_port=9999,
        username='api',
        password='changeme',
    ),
    Server(
        id='jp-tyo',
        name='Tokyo, Japan',
        host='jp.example.net',
        api_port=9999,
        username='api',
        password='changeme',
    ),
    Server(
        id='nl-ams',
        name='Amsterdam, Netherlands',
        host='nl.example.net',
        api_port=9999,
        username='api',
        password='changeme',
    ),
]

DEFAULT_SERVER = BUILTIN_SERVERS[0]


def _settings():
    return Gio.Settings.new(SETTINGS_SCHEMA)


def load_servers():
    """Return builtin + user servers."""
    user = []
    for tup in _settings().get_value('servers'):
        # (id, name, flag, host, username, password, api_port, socks_port)
        sid, name, _flag, host, username, password, api_port, socks_port = tup
        user.append(Server(
            id=sid or f'user-{uuid.uuid4().hex[:8]}',
            name=name or host, host=host,
            username=username, password=password,
            api_port=api_port or 9999, socks_port=socks_port or 0,
        ))
    return BUILTIN_SERVERS + user


def _pack_tuples(tuples):
    """Build a GVariant of type a(ssssssii) from plain tuples."""
    vb = GLib.VariantBuilder.new(GLib.VariantType.new(SERVERS_VARIANT_TYPE))
    for t in tuples:
        vb.add_value(GLib.Variant.new_tuple(
            *[GLib.Variant.new_string(str(x)) for x in t[:6]],
            GLib.Variant.new_int32(int(t[6])),
            GLib.Variant.new_int32(int(t[7])),
        ))
    return vb.end()


def save_user_server(server: Server):
    """Append a server to the user list in GSettings.

    The legacy 'flag' field is stored as an empty string.
    """
    settings = _settings()
    current = [tuple(t) for t in settings.get_value('servers')]
    current.append((server.id, server.name, '', server.host,
                    server.username, server.password,
                    server.api_port, server.socks_port))
    settings.set_value('servers', _pack_tuples(current))


def remove_user_server(server_id: str):
    settings = _settings()
    kept = [tuple(t) for t in settings.get_value('servers')
            if t[0] != server_id]
    settings.set_value('servers', _pack_tuples(kept))


def get_selected_server_id() -> str:
    return _settings().get_string('selected-server')


def set_selected_server_id(server_id: str):
    _settings().set_string('selected-server', server_id)
