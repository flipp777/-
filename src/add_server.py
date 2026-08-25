# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

import uuid

from gettext import gettext as _gettext

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')

from gi.repository import Adw, GObject, Gtk  # noqa: E402

from .hysteria2_api.models import Server
from .link_parser import LinkError, parse_hysteria2_link
from .servers import save_user_server


@Gtk.Template(resource_path='/ru/dlos/Vpn/add_server.ui')
class AddServerDialog(Adw.PreferencesDialog):
    __gtype_name__ = 'AddServerDialog'

    link_row = Gtk.Template.Child()
    name_row = Gtk.Template.Child()
    host_row = Gtk.Template.Child()
    password_row = Gtk.Template.Child()
    server_port_row = Gtk.Template.Child()
    port_row = Gtk.Template.Child()
    import_button = Gtk.Template.Child()
    add_button = Gtk.Template.Child()

    __gsignals__ = {
        'server-added': (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._link_info = None  # params captured from a hysteria2:// link
        self.link_row.connect('changed', self.on_link_changed)
        self.import_button.connect('clicked', self.on_import_clicked)
        self.add_button.connect('clicked', self._on_add_clicked)

    # -- link import ---------------------------------------------------------

    def on_link_changed(self, row):
        """Auto-fill as soon as a valid hysteria2:// link is pasted."""
        text = row.get_text().strip()
        if text.lower().startswith(('hysteria2://', 'hy2://')):
            try:
                self._apply_link(text)
            except LinkError:
                pass  # incomplete link still being typed — stay quiet

    def on_import_clicked(self, *_):
        text = self.link_row.get_text().strip()
        if not text:
            return
        try:
            self._apply_link(text)
        except LinkError as exc:
            self.link_row.add_css_class('error')
            toast = Adw.Toast(
                title=_gettext('Could not read the link: {}').format(exc),
                timeout=3)
            self.add_toast(toast)

    def _apply_link(self, text):
        info = parse_hysteria2_link(text)
        self.link_row.remove_css_class('error')
        if info['name']:
            self.name_row.set_text(info['name'])
        self.host_row.set_text(info['host'])
        self.port_row.set_value(info['port'])
        self.server_port_row.set_value(info['port'])
        self.password_row.set_text(info['password'])
        # Remember the link-only params (obfs / insecure / sni) so they are
        # written into the server's JSON config when "Add" is pressed.
        self._link_info = info
        return info

    # -- save ----------------------------------------------------------------

    def _validate(self):
        if not self.host_row.get_text().strip():
            self.host_row.add_css_class('error')
            return False
        self.host_row.remove_css_class('error')
        return True

    def _on_add_clicked(self, *_):
        if not self._validate():
            return
        link = self._link_info or {}
        server = Server(
            id=f'user-{uuid.uuid4().hex[:8]}',
            name=self.name_row.get_text().strip() or self.host_row.get_text().strip(),
            host=self.host_row.get_text().strip(),
            username='',
            password=self.password_row.get_text(),
            api_port=int(self.port_row.get_value()),
            socks_port=0,
            server_port=int(self.server_port_row.get_value()),
            sni=link.get('sni') or '',
            insecure=bool(link.get('insecure')),
            obfs=link.get('obfs') or '',
            obfs_password=link.get('obfs_password') or '',
        )
        save_user_server(server)
        self.emit('server-added', server)
        self.close()
