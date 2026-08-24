# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Per-server connection configs stored as JSON files.

Each server gets its own hysteria2 client config JSON, persisted under
the app config dir (XDG_CONFIG_HOME/vpn/servers/<server-id>.json).
Built-in servers get a generated default config on first access; user
edits are preserved and used verbatim by the tunnel.
"""

import json
import os

from .hysteria2_api.models import Server


def _configs_dir() -> str:
    base = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser(
        '~/.config')
    path = os.path.join(base, 'vpn', 'servers')
    os.makedirs(path, exist_ok=True)
    return path


def _safe_id(server_id: str) -> str:
    """Sanitize a server id for use as a file name."""
    return ''.join(
        c if c.isalnum() or c in '-_' else '_' for c in server_id)


def _config_path(server_id: str) -> str:
    return os.path.join(_configs_dir(), f'{_safe_id(server_id)}.json')


def generate_default_config(server: Server) -> dict:
    """Build the default client config for `server`."""
    socks_port = int(server.socks_port) if server.socks_port else 1080
    host = server.host
    port = int(server.server_port) if server.server_port else 443
    sni = server.sni or host
    tls: dict = {'sni': sni}
    if server.insecure:
        tls['insecure'] = True
    cfg = {
        'server': f'{host}:{port}',
        'auth': server.tunnel_password,
        'socks5': {'listen': f'127.0.0.1:{socks_port}'},
        'http': {'listen': f'127.0.0.1:{socks_port + 1}'},
        'tls': tls,
    }
    if server.obfs and server.obfs.lower() == 'salamander':
        cfg['obfs'] = {
            'type': 'salamander',
            'salamander': {'password': server.obfs_password},
        }
    return cfg


def load_server_config(server: Server) -> dict:
    """Return the stored JSON config for `server`.

    If none exists yet (first open), a default is generated and saved.
    """
    path = _config_path(server.id)
    if os.path.isfile(path):
        try:
            with open(path) as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass  # fall through to regenerate
    cfg = generate_default_config(server)
    save_server_config(server.id, cfg)
    return cfg


def save_server_config(server_id: str, cfg: dict):
    """Persist `cfg` as the config for `server_id`."""
    path = _config_path(server_id)
    tmp = path + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)
        fh.write('\n')
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def delete_server_config(server_id: str):
    """Remove the stored config file for `server_id` (if any)."""
    try:
        os.unlink(_config_path(server_id))
    except OSError:
        pass


def validate_config_json(text: str):
    """Parse `text`; return the parsed dict.

    Raises ValueError with a human-readable message on invalid JSON or
    when the top-level value is not an object.
    """
    try:
        cfg = json.loads(text)
    except ValueError as exc:
        raise ValueError(f'Invalid JSON: {exc}') from exc
    if not isinstance(cfg, dict):
        raise ValueError('Config must be a JSON object ({…})')
    return cfg


def to_pretty_json(cfg: dict) -> str:
    return json.dumps(cfg, indent=2, ensure_ascii=False)
