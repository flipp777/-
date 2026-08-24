# Copyright 2026 vi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Editor dialog for a server's JSON connection config."""

from gettext import gettext as _

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')

from gi.repository import Adw, GObject, Gtk  # noqa: E402

from . import server_config
from .hysteria2_api.models import Server  # noqa: F401  (typing/docs)


@Gtk.Template(resource_path='/ru/dlos/Vpn/server_config_editor.ui')
class ServerConfigDialog(Adw.Dialog):
    """View/edit the JSON client config of one server.

    Signals:
      - 'config-saved' (server): the config was saved successfully
      - 'server-deleted' (server): the user deleted this server
    """

    __gtype_name__ = 'ServerConfigDialog'

    title_widget = Gtk.Template.Child()
    delete_button = Gtk.Template.Child()
    save_button = Gtk.Template.Child()
    error_banner_bin = Gtk.Template.Child()
    hint_label = Gtk.Template.Child()
    config_view = Gtk.Template.Child()

    __gsignals__ = {
        'config-saved': (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        'server-deleted': (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self, server: Server, deletable: bool = True, **kwargs):
        super().__init__(**kwargs)
        self._server = server
        self._banner = None

        self.title_widget.set_title(server.name)

        # Built-in servers cannot be deleted from here.
        self.delete_button.set_visible(deletable)

        # Load current config text.
        cfg = server_config.load_server_config(server)
        buf = self.config_view.get_buffer()
        buf.set_text(server_config.to_pretty_json(cfg))

    # -- helpers -------------------------------------------------------------

    def _get_text(self) -> str:
        buf = self.config_view.get_buffer()
        start, end = buf.get_bounds()
        return buf.get_text(start, end, True)

    def _show_error(self, message: str):
        if self._banner is None:
            self._banner = Adw.Banner(button_label=_('Revert'))
            self.error_banner_bin.set_child(self._banner)
            self._banner.connect('button-clicked', self._on_revert_clicked)
        self._banner.set_title(message)
        self._banner.set_revealed(True)

    def _hide_error(self):
        if self._banner is not None:
            self._banner.set_revealed(False)

    def _on_revert_clicked(self, *_):
        cfg = server_config.load_server_config(self._server)
        buf = self.config_view.get_buffer()
        buf.set_text(server_config.to_pretty_json(cfg))
        self._hide_error()

    # -- template callbacks ----------------------------------------------------

    @Gtk.Template.Callback()
    def on_save_clicked(self, *_):
        text = self._get_text()
        try:
            cfg = server_config.validate_config_json(text)
        except ValueError as exc:
            self._show_error(str(exc))
            return
        server_config.save_server_config(self._server.id, cfg)
        self._hide_error()
        self.emit('config-saved', self._server)
        self.close()

    @Gtk.Template.Callback()
    def on_delete_clicked(self, *args):
        confirm = Adw.AlertDialog(
            title=_('Delete server?'),
            body=_('%s and its connection settings will be removed.')
                 % self._server.name,
        )
        confirm.add_response('cancel', _('Cancel'))
        confirm.add_response('delete', _('Delete'))
        confirm.set_response_appearance('delete', Adw.ResponseAppearance.DESTRUCTIVE)
        confirm.connect('response', self._on_delete_response)
        confirm.present(self)

    def _on_delete_response(self, dlg, response):
        if response == 'delete':
            self.emit('server-deleted', self._server)
            self.close()
