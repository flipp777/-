# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

from gettext import gettext as _

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')

from gi.repository import Adw, GObject, GLib, Gtk  # noqa: E402

from .hysteria2_api.models import Server
from .servers import load_servers, remove_user_server


@Gtk.Template(resource_path='/ru/dlos/Vpn/server_picker.ui')
class ServerPickerDialog(Adw.Dialog):
    __gtype_name__ = 'ServerPickerDialog'

    server_list = Gtk.Template.Child()

    __gsignals__ = {
        'server-selected': (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self, current: Server | None = None, **kwargs):
        super().__init__(**kwargs)
        self.set_title(_('Choose a server'))
        self._current = current
        for srv in load_servers():
            self.server_list.append(self._make_row(srv))
    def _make_row(self, srv):
        row = Adw.ActionRow(title=srv.name, subtitle=srv.host)
        check = Gtk.Image(icon_name='object-select-symbolic')
        row.add_suffix(check)
        check.set_visible(bool(self._current and srv.id == self._current.id))
        if srv.id.startswith('user-'):
            btn = Gtk.Button(
                icon_name='user-trash-symbolic',
                valign=Gtk.Align.CENTER)
            btn.add_css_class('flat')
            btn.set_tooltip_text(_('Remove server'))
            btn.connect('clicked', self._on_remove_clicked, srv)
            row.add_suffix(btn)
        row._server = srv
        row._check = check
        # GtkListBoxRow.activated fires on a single click/Enter for every row,
        # independent of the list's selection mode.
        row.connect('activated', self._on_row_activated)
        return row

    def _on_remove_clicked(self, btn, srv):
        remove_user_server(srv.id)

        # drop the row; keep dialog open so the user can keep browsing
        for r in list(self.server_list):
            if getattr(r, '_server', None) and r._server.id == srv.id:
                self.server_list.remove(r)
                break

    def _on_row_activated(self, row):
        """Fires on a single click / Enter on the row."""
        server = row._server
        # Update the check marks so the picked row shows its tick immediately.
        for r in self.server_list:
            if getattr(r, '_check', None) is not None:
                r._check.set_visible(r is row)
        if server.id == self._current.id:
            # same server chosen — just dismiss
            GLib.timeout_add(50, self._do_close)
            return
        # Defer applying + closing so we never re-enter GTK layout inside the
        # activation emission (that froze the render loop).
        GLib.idle_add(self._finish_selection, server)

    def _finish_selection(self, server):
        self.emit('server-selected', server)
        GLib.timeout_add(50, self._do_close)
        return False

    def _do_close(self):
        self.close()
        return False
