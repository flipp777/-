# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

"""GNOME system proxy integration.

When the tunnel is up we point org.gnome.system.proxy at the local
hysteria listener (SOCKS5 + HTTP). The user's previous proxy settings are
snapshotted before the first write and restored on disconnect, so the app
never clobbers a manually configured proxy permanently.

Inside a Flatpak sandbox GSettings writes never reach the host dconf
database, so every read/write goes through `flatpak-spawn --host gsettings`
instead (requires the org.freedesktop.Flatpak talk permission). On a plain
install the normal Gio.Settings path is used.
"""

import json
import os
import subprocess

PROXY_SCHEMA = 'org.gnome.system.proxy'
_MODE_KEY = 'mode'
_SNAPSHOT_FILE = os.path.join(
    os.path.expanduser('~/.config/vpn'), 'proxy-snapshot.json')

_SOCKS_KEYS = ('host', 'port')
_HTTP_KEYS = ('host', 'port', 'use-authentication')

_IN_FLATPAK = os.path.exists('/.flatpak-info')


def _gsettings(*args: str) -> str:
    """Run gsettings on the host (flatpak) or in-process otherwise."""
    if _IN_FLATPAK:
        result = subprocess.run(
            ['flatpak-spawn', '--host', 'gsettings', *args],
            capture_output=True, text=True, timeout=10)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or 'gsettings failed')
        return result.stdout.strip()
    from gi.repository import Gio, GLib
    action, schema_id, key = args[0], args[1], args[2]
    child = Gio.Settings.new(schema_id)
    if action == 'get':
        out = child.get_value(key)
        if out.is_of_type(GLib.VariantType.new('b')):
            return 'true' if out.get_boolean() else 'false'
        return str(out.unpack())
    if action == 'set':
        child.set_value(key, GLib.Variant.parse(None, args[3]))
        return ''
    raise ValueError(f'unsupported action {action}')


def _get(schema_id: str, key: str):
    """Read one key; returns python value."""
    out = _gsettings('get', PROXY_SCHEMA + schema_id, key)
    if out in ('true', 'false'):
        return out == 'true'
    try:
        return int(out)
    except ValueError:
        return out.strip("'\"")


def _set(suffix: str, key: str, value):
    if isinstance(value, bool):
        raw = 'true' if value else 'false'
    elif isinstance(value, int):
        raw = str(value)
    else:
        raw = "'" + str(value).replace("'", "\\'") + "'"
    _gsettings('set', PROXY_SCHEMA + suffix, key, raw)


def apply_proxy(socks_port: int):
    """Point GNOME at the local hysteria proxy listeners.

    Snapshots the user's current settings once (snapshot file persists so
    an app crash never loses them), then sets mode=manual with SOCKS and
    HTTP pointing at 127.0.0.1.
    """
    if not os.path.exists(_SNAPSHOT_FILE):
        snapshot = {
            'mode': _get('', _MODE_KEY),
            'socks': {k: _get('.socks', k) for k in _SOCKS_KEYS},
            'http': {k: _get('.http', k) for k in _HTTP_KEYS},
        }
        os.makedirs(os.path.dirname(_SNAPSHOT_FILE), exist_ok=True)
        with open(_SNAPSHOT_FILE, 'w') as fh:
            json.dump(snapshot, fh)

    _set('.socks', 'host', '127.0.0.1')
    _set('.socks', 'port', int(socks_port))
    _set('.http', 'host', '127.0.0.1')
    _set('.http', 'port', int(socks_port) + 1)
    _set('.http', 'use-authentication', False)
    _set('', _MODE_KEY, 'manual')


def restore_proxy():
    """Restore the snapshotted user proxy settings, or just turn the mode
    off when there is nothing to restore."""
    try:
        with open(_SNAPSHOT_FILE) as fh:
            snapshot = json.load(fh)
    except (OSError, ValueError):
        _set('', _MODE_KEY, 'none')
        return

    for group, keys in (('socks', _SOCKS_KEYS), ('http', _HTTP_KEYS)):
        saved = snapshot.get(group, {})
        for key in keys:
            if key in saved:
                _set('.' + group, key, saved[key])
    _set('', _MODE_KEY, snapshot.get('mode', 'none'))
    try:
        os.remove(_SNAPSHOT_FILE)
    except OSError:
        pass


def has_snapshot() -> bool:
    """True while an applied proxy state is waiting to be restored."""
    return os.path.exists(_SNAPSHOT_FILE)
