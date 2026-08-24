# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

import uuid

from gettext import gettext as _

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')

from gi.repository import Adw, GObject, Gtk  # noqa: E402

from .hysteria2_api.models import Server
from .link_parser import parse_hysteria2_link
from .servers import save_user_server


@Gtk.Template(resource_path='/ru/dlos/Vpn/add_server.ui')
class AddServerDialog(Adw.PreferencesDialog):
    __gtype_name__ = 'AddServerDialog'

    link_row = Gtk.Template.Child()
    name_row = Gtk.Template.Child()
    host_row = Gtk.Template.Child()
    username_row = Gtk.Template.Child()
    password_row = Gtk.Template.Child()
    server_port_row = Gtk.Template.Child()
    port_row = Gtk.Template.Child()

    __gsignals__ = {
        'server-added': (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._link_info = None  # params captured from a hysteria2:// link
        # "Add" action button at the bottom of the page (libadwaita style)
        add_btn = Gtk.Button(label=_('Add Server'))
        add_btn.add_css_class('suggested-action')
        add_btn.add_css_class('pill')
        add_btn.set_margin_top(12)
        add_btn.set_margin_bottom(24)
        add_btn.connect('clicked', self._on_add_clicked)

        self._button_page = Adw.PreferencesPage()
        grp = Adw.PreferencesGroup()
        grp.add(add_btn)
        self._button_page.add(grp)
        self.add(self._button_page)

    def _validate(self):
        if not self.host_row.get_text().strip():
            self.host_row.add_css_class('error')
            return False
        self.host_row.remove_css_class('error')
        return True

    # -- link import ---------------------------------------------------------

    @Gtk.Template.Callback()
    def on_link_changed(self, row):
        """Auto-fill as soon as a valid hysteria2:// link is pasted."""
        text = row.get_text().strip()
        if text.lower().startswith(('hysteria2://', 'hy2://')):
            self._apply_link(text)

    @Gtk.Template.Callback()
    def on_import_clicked(self, *_):
        text = self.link_row.get_text().strip()
        try:
            self._apply_link(text)
        except Exception:
            self.link_row.add_css_class('error')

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

    def _on_add_clicked(self, *_):
        if not self._validate():
            return
        link = self._link_info or {}
        server = Server(
            id=f'user-{uuid.uuid4().hex[:8]}',
            name=self.name_row.get_text().strip() or self.host_row.get_text().strip(),
            host=self.host_row.get_text().strip(),
            username=self.username_row.get_text(),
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
