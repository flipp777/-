# window.py
#
# Copyright 2026 vi
#
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import threading
import uuid

from gettext import gettext as _

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from .connection import TunnelConnection, ConnectionError as TunnelError
from .hysteria2_api import (
    Hysteria2Client,
    Hysteria2Error,
)
from .hysteria2_api.models import Server
from .link_parser import LinkError, parse_hysteria2_link
from .servers import (
    load_servers,
    remove_user_server,
    save_user_server,
    get_selected_server_id,
    set_selected_server_id,
    get_verbose_logging,
    set_verbose_logging,
    get_system_proxy,
    set_system_proxy,
)
from . import system_proxy


@Gtk.Template(resource_path='/ru/dlos/Vpn/window.ui')
class VpnWindow(Adw.ApplicationWindow):
    __gtype_name__ = 'VpnWindow'

    nav_view = Gtk.Template.Child()
    power_button = Gtk.Template.Child()
    connect_label_button = Gtk.Template.Child()
    server_row = Gtk.Template.Child()
    server_name = Gtk.Template.Child()
    status_page = Gtk.Template.Child()

    # settings page widgets
    prefs_servers_list = Gtk.Template.Child()
    add_server_button = Gtk.Template.Child()
    verbose_logging_row = Gtk.Template.Child()
    system_proxy_row = Gtk.Template.Child()
    open_log_row = Gtk.Template.Child()
    open_log_button = Gtk.Template.Child()

    # add-server page widgets (in-window page, not a dialog)
    link_card = Gtk.Template.Child()
    link_row = Gtk.Template.Child()
    name_row = Gtk.Template.Child()
    host_row = Gtk.Template.Child()
    password_row = Gtk.Template.Child()
    server_port_row = Gtk.Template.Child()
    port_row = Gtk.Template.Child()
    add_button = Gtk.Template.Child()
    picker_servers_list = Gtk.Template.Child()

    # server config editor page widgets
    config_title_widget = Gtk.Template.Child()
    config_save_button = Gtk.Template.Child()
    error_banner_bin = Gtk.Template.Child()
    hint_label = Gtk.Template.Child()
    config_view = Gtk.Template.Child()

    # per-state: power style class, status icon, status title, pill label+class
    STATES = {
        'disconnected': dict(
            power='state-disconnected',
            icon='network-vpn-disconnected-symbolic',
            title=_('Disconnected'),
            desc=_('Tap the button to connect to the VPN'),
        ),
        'connecting': dict(
            power='state-connecting',
            icon='content-loading-symbolic',
            title=_('Connecting…'),
            desc=_('Contacting %s'),
        ),
        'connected': dict(
            power='state-connected',
            icon='security-high-symbolic',
            title=_('Connected'),
            desc=_('Protected via %s'),
        ),
    }

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._state = 'disconnected'
        self._server = self._restore_server()
        self._traffic_timer_id = None
        self._tunnel = None  # TunnelConnection while connected

        self.power_button.connect('clicked', self.on_power_clicked)
        # The <style> block in the template does not survive template init
        # reliably for child objects — add classes explicitly.
        btn = self.power_button
        btn.add_css_class('power-button')
        if not btn.has_css_class('state-disconnected'):
            btn.add_css_class('state-disconnected')
        # The <style> block in the template is unreliable for child
        # objects — add the card style class explicitly.
        self.server_row.add_css_class('server-row')
        self.server_row.connect('clicked', self.on_server_row_clicked)
        self.add_server_button.connect('clicked', self._on_add_clicked)

        # Diagnostics: verbose logging switch + open log button.
        self.verbose_logging_row.set_active(get_verbose_logging())
        self.verbose_logging_row.connect(
            'notify::active', self._on_verbose_logging_toggled)
        self.system_proxy_row.set_active(get_system_proxy())
        self.system_proxy_row.connect(
            'notify::active', self._on_system_proxy_toggled)
        # If a previous session crashed with the proxy applied, restore now.
        if system_proxy.has_snapshot():
            try:
                system_proxy.restore_proxy()
            except Exception as exc:
                print(f'proxy snapshot restore failed: {exc}')
        self.open_log_button.connect('clicked', self._on_open_log_clicked)

        # Add-server page (in-window): link import + form.
        self._link_info = None  # params captured from a hysteria2:// link
        self.link_row.connect('changed', self._on_link_changed)
        self.add_button.connect('clicked', self._on_add_server_confirm)
        # Server config editor page: save button sits under the JSON editor.
        self.config_save_button.connect('clicked', self._on_config_save_clicked)

        # in-window settings action (menu -> Settings)
        action = Gio.SimpleAction.new('open-settings', None)
        action.connect('activate', lambda *_: self.open_settings())
        self.add_action(action)

        css = Gtk.CssProvider()
        css.load_from_resource('/ru/dlos/Vpn/style.css')
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self._update_server_label()
        self._apply_state_visuals()
        self._populate_prefs_servers()
        self.connect('close-request', self._on_close_request)

    def _on_close_request(self, *_):
        # Tear the tunnel down synchronously (terminate+wait is fast) so
        # the ports are released before we go, then quit the process —
        # otherwise GApplication lingers as a D-Bus service holding state.
        self._state = 'disconnected'
        self._stop_connection()
        self.get_application().quit()
        return False

    # -- state ---------------------------------------------------------------

    @property
    def server(self):
        return self._server

    @property
    def state(self):
        return self._state

    @state.setter
    def state(self, value):
        if value not in self.STATES:
            raise ValueError(f'unknown state: {value}')
        old = self.STATES[self._state]['power']
        ctx = self.power_button.get_style_context()
        ctx.remove_class(old)
        self._state = value
        self._apply_state_visuals()

    def _apply_state_visuals(self):
        info = self.STATES[self._state]
        self.power_button.get_style_context().add_class(info['power'])
        try:
            self.status_page.set_icon_name(info['icon'])
            self.status_page.set_title(info['title'])
        except AttributeError:
            pass
        desc = info['desc']
        if '%s' in desc:
            if self._server is None:
                desc = _('Add a server to get started')
            else:
                desc = desc % self._server.name
        self.status_page.set_description(desc)
        pill_ctx = self.connect_label_button.get_style_context()
        for c in ('pill-connect', 'pill-disconnect'):
            pill_ctx.remove_class(c)
        if self._state == 'connected':
            self.connect_label_button.set_label(_('Tap to Disconnect'))
            pill_ctx.add_class('pill-disconnect')
        elif self._state == 'connecting':
            self.connect_label_button.set_label(_('Connecting…'))
            pill_ctx.add_class('pill-connect')
        else:
            self.connect_label_button.set_label(_('Tap to Connect'))
            pill_ctx.add_class('pill-connect')
        was_connected = info['power'] == 'state-connected'
        if not was_connected:
            self._stop_traffic_polling()

    # -- settings page (in-window navigation) ---------------------------------

    def open_settings(self, *_):
        # Rebuild the server list only when needed; pushing while already on
        # the settings page is a no-op. Navigation is deferred to an idle so
        # that menu popovers finish their close animation first — pushing
        # synchronously from a menu callback can deadlock the GTK render loop.
        if self.nav_view.get_visible_page().get_tag() == 'settings':
            self._populate_prefs_servers()
            return
        self._populate_prefs_servers()
        GLib.idle_add(lambda: (self.nav_view.push_by_tag('settings'), False)[1])

    def _populate_prefs_servers(self):
        for child in list(self.prefs_servers_list):
            self.prefs_servers_list.remove(child)
        for srv in load_servers():
            self.prefs_servers_list.append(self._make_prefs_row(srv))

    def _make_prefs_row(self, srv):
        row = Adw.ActionRow(title=srv.name, subtitle=f'{srv.host}:{srv.api_port}')
        # Check mark showing the currently selected server.
        check = Gtk.Image(icon_name='object-select-symbolic')
        check.set_visible(
            self._server is not None and srv.id == self._server.id)
        row.add_suffix(check)
        row._check = check
        if srv.id.startswith('user-'):
            btn = Gtk.Button(
                icon_name='user-trash-symbolic',
                valign=Gtk.Align.CENTER)
            btn.add_css_class('flat')
            btn.set_tooltip_text(_('Remove server'))
            btn.connect('clicked', self._on_remove_clicked, srv)
            row.add_suffix(btn)
        else:
            tag = Gtk.Label(label=_('Built-in'))
            tag.add_css_class('dim-label')
            row.add_suffix(tag)
        row._prefs_server = srv
        row.set_activatable(True)
        # Clicking a row selects that server and opens its JSON config editor.
        edit_btn = Gtk.Button(
            icon_name='document-edit-symbolic',
            valign=Gtk.Align.CENTER)
        edit_btn.add_css_class('flat')
        edit_btn.set_tooltip_text(_('Edit connection settings (JSON)'))
        edit_btn.connect('clicked', self._on_edit_config_clicked, srv)
        row.add_suffix(edit_btn)
        # Clicking the row itself selects the server.
        row.connect('activated', self._on_prefs_row_activated)
        return row

    def _on_prefs_row_activated(self, row):
        self._switch_to(row._prefs_server)
        # Refresh the check marks so the picked row shows its tick.
        for r in self.prefs_servers_list:
            if getattr(r, '_check', None) is not None:
                r._check.set_visible(r is row)

    def _on_edit_config_clicked(self, _btn, srv):
        self.open_server_config(srv)

    def _on_verbose_logging_toggled(self, row, _pspec):
        set_verbose_logging(row.get_active())
        if row.get_active():
            from .connection import get_log_path
            self._show_error(
                _('Verbose logging enabled'),
                _('The log file will be filled on the next connection.\n'
                  'Path: %s') % get_log_path())

    def _on_open_log_clicked(self, *_):
        import subprocess
        from .connection import get_log_path
        path = get_log_path()
        # Make sure the file exists so opening it never fails.
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'a').close()
        try:
            subprocess.Popen(
                ['xdg-open', path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def open_server_config(self, server):
        """Open the JSON config editor page in the same window."""
        from . import server_config
        self._config_server = server
        self.config_title_widget.set_title(server.name)
        self._config_banner = None
        self.error_banner_bin.set_child(None)
        cfg = server_config.load_server_config(server)
        buf = self.config_view.get_buffer()
        buf.set_text(server_config.to_pretty_json(cfg))
        if self.nav_view.get_visible_page().get_tag() != 'server-config':
            self.nav_view.push_by_tag('server-config')

    def _get_config_text(self):
        buf = self.config_view.get_buffer()
        start, end = buf.get_bounds()
        return buf.get_text(start, end, True)

    def _show_config_error(self, message):
        if getattr(self, '_config_banner', None) is None:
            banner = Adw.Banner(button_label=_('Revert'))
            self.error_banner_bin.set_child(banner)
            banner.connect('button-clicked', self._on_config_revert)
            self._config_banner = banner
        self._config_banner.set_title(message)
        self._config_banner.set_revealed(True)

    def _on_config_revert(self, *_):
        from . import server_config
        cfg = server_config.load_server_config(self._config_server)
        buf = self.config_view.get_buffer()
        buf.set_text(server_config.to_pretty_json(cfg))
        if self._config_banner is not None:
            self._config_banner.set_revealed(False)

    def _on_config_save_clicked(self, *_):
        from . import server_config
        text = self._get_config_text()
        try:
            cfg = server_config.validate_config_json(text)
        except ValueError as exc:
            self._show_config_error(str(exc))
            return
        server_config.save_server_config(self._config_server.id, cfg)
        if self._config_banner is not None:
            self._config_banner.set_revealed(False)
        self._on_config_saved(None, self._config_server)
        self.nav_view.pop_to_tag('settings')

    def _on_config_saved(self, _dlg, server):
        # New config applies to future connections; reconnect if active.
        if (self._server is not None and self._server.id == server.id
                and self._state in ('connected', 'connecting')):
            threading.Thread(
                target=self._reconnect_thread,
                args=(server,),
                daemon=True).start()

    def _on_server_deleted_from_editor(self, _dlg, server):
        from .server_config import delete_server_config
        remove_user_server(server.id)
        delete_server_config(server.id)
        self._populate_prefs_servers()
        if self._server is not None and self._server.id == server.id:
            self._select_fallback_server()

    # -- add-server page (in-window) -------------------------------------------

    def _on_add_clicked(self, *_):
        """Open the add-server page inside the same window."""
        self._link_info = None
        self.nav_view.push_by_tag('add-server')

    def _on_link_changed(self, row):
        """Auto-fill as soon as a valid hysteria2:// link is pasted."""
        text = row.get_text().strip()
        if text.lower().startswith(('hysteria2://', 'hy2://')):
            try:
                self._apply_link(text)
            except LinkError:
                pass  # incomplete link still being typed — stay quiet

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

    def _on_add_server_confirm(self, *_):
        if not self.host_row.get_text().strip():
            self.host_row.add_css_class('error')
            return
        self.host_row.remove_css_class('error')
        link = self._link_info or {}
        server = Server(
            id=f'user-{uuid.uuid4().hex[:8]}',
            name=(self.name_row.get_text().strip()
                  or self.host_row.get_text().strip()),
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
        self._populate_prefs_servers()
        self._switch_to(server)
        self.nav_view.pop_to_tag('main')

    def _on_remove_clicked(self, _btn, srv):
        remove_user_server(srv.id)
        self._populate_prefs_servers()
        if self._server is not None and self._server.id == srv.id:
            self._select_fallback_server()

    def _select_fallback_server(self):
        """After removing the active server, pick another one or clear."""
        servers = load_servers()
        wanted = get_selected_server_id()
        fallback = next((s for s in servers if s.id == wanted), None)
        if fallback is None and servers:
            fallback = servers[0]
        if fallback is not None:
            self._switch_to(fallback)
        else:
            self._server = None
            set_selected_server_id('')
            self.state = 'disconnected'
            self._update_server_label()
            self._apply_state_visuals()

    def _switch_to(self, server):
        changed = (self._server is None
                   or server.id != self._server.id)
        self._server = server
        set_selected_server_id(server.id)
        self._update_server_label()
        if changed and self._state in ('connected', 'connecting'):
            # Reconnect to the new server: stop the old tunnel first.
            threading.Thread(
                target=self._reconnect_thread,
                args=(server,),
                daemon=True).start()

    def _reconnect_thread(self, server):
        """Worker thread: stop current tunnel, then start a new one."""
        self._stop_connection()
        GLib.idle_add(self._set_connecting_ui)
        self._start_connection(server)

    def _set_connecting_ui(self):
        if self._state != 'disconnected':
            self.state = 'connecting'
        return False

    # -- server restore --------------------------------------------------------

    def on_servers_changed(self, _prefs=None):
        """Legacy hook kept for compatibility."""
        pass

    def _restore_server(self):
        """Pick the last selected server, or None when nothing is set."""
        wanted = get_selected_server_id()
        if wanted:
            for srv in load_servers():
                if srv.id == wanted:
                    return srv
        servers = load_servers()
        if servers:
            return servers[0]
        self._server = None
        return None

    # -- UI callbacks ----------------------------------------------------------

    def on_power_clicked(self, *_):
        if self._state == 'connecting':
            return  # debounce while a check is running
        if self._state == 'connected':
            self.state = 'disconnected'
            threading.Thread(
                target=self._stop_connection, daemon=True).start()
        elif self._server is not None:
            self.state = 'connecting'
            threading.Thread(
                target=self._start_connection,
                args=(self._server,),
                daemon=True).start()

    def on_server_row_clicked(self, *_):
        """Open the server picker page inside the same window."""
        print('PICKER: main screen server row clicked', flush=True)
        self._populate_picker_servers()
        self.nav_view.push_by_tag('server-picker')
        GLib.timeout_add(600, lambda: (
            print('PICKER: visible page now =',
                  self.nav_view.get_visible_page().get_tag(),
                  '| rows in list =',
                  len(list(self.picker_servers_list)),
                  '| row activatable =',
                  [r.get_activatable() for r in self.picker_servers_list],
                  flush=True), False)[1])

    def _populate_picker_servers(self):
        for child in list(self.picker_servers_list):
            self.picker_servers_list.remove(child)
        for srv in load_servers():
            row = Adw.ActionRow(title=srv.name, subtitle=srv.host)
            check = Gtk.Image(icon_name='object-select-symbolic')
            row.add_suffix(check)
            check.set_visible(
                self._server is not None and srv.id == self._server.id)
            row._server = srv
            row._check = check
            # Adw.ActionRow inside a boxed list may come up non-activatable;
            # force it so a real click fires 'activated' / 'row-activated'.
            row.set_activatable(True)
            # Click path: the listbox 'row-activated' signal (wired in
            # window.ui) fires on a real click; keep the per-row signal too
            # for programmatic activation in tests.
            row.connect('activated', self._on_picker_row_activated)
            self.picker_servers_list.append(row)

    def on_picker_row_activated(self, _list, row):
        """GtkListBox::row-activated — fired by a real mouse/touch click."""
        print('PICKER: listbox row-activated fired for',
              getattr(row, '_server', None) and row._server.id, flush=True)
        self._on_picker_row_activated(row)

    def _on_picker_row_activated(self, row):
        server = row._server
        print('PICKER: switching to', server.id, flush=True)
        # Tick immediately so the choice is visible before navigating back.
        for r in self.picker_servers_list:
            if getattr(r, '_check', None) is not None:
                r._check.set_visible(r is row)
        if self._server is None or server.id != self._server.id:
            self._switch_to(server)
        self.nav_view.pop_to_tag('main')

    def _update_server_label(self):
        self.server_name.set_label(
            self._server.name if self._server else _('No server'))

    # -- backend thread --------------------------------------------------------

    AUTH_RETRY_DELAYS = (2, 4)  # seconds; server slot may free up shortly

    def _start_connection(self, server):
        """Runs in a worker thread: launch the hysteria client, then
        verify the server's stats API is answering. Auth rejections are
        retried a couple of times — some servers briefly reject when
        their connection limit is momentarily reached."""
        started = False
        err = None
        tunnel = None
        for attempt in range(len(self.AUTH_RETRY_DELAYS) + 1):
            tunnel = TunnelConnection(server)
            # Register immediately so close-request can stop this very
            # instance (start() checks the flag as soon as the process
            # appears and during its wait loop).
            self._tunnel = tunnel
            try:
                started = tunnel.start(timeout=8.0)
                err = None if started else self._describe_startup_failure(tunnel)
            except TunnelError as exc:
                started = False
                err = str(exc)
            if not started and attempt < len(self.AUTH_RETRY_DELAYS) \
                    and self._is_auth_failure(err):
                delay = self.AUTH_RETRY_DELAYS[attempt]
                print(f'auth rejected, retrying in {delay}s '
                      f'(attempt {attempt + 1})')
                self._stop_connection()
                import time as _time
                _time.sleep(delay)
                if self._state != 'connecting':
                    return  # user cancelled while we waited
                continue
            break

        if not started:
            if tunnel is not None:
                tunnel.stop()
            GLib.idle_add(self._finish_connect_check, server, False, err)
            return

        if tunnel.stop_requested:
            # App/window closed while we were connecting: tunnel already
            # stopped by stop(); do not adopt it or touch the proxy.
            GLib.idle_add(self._finish_connect_check, server, False, None)
            return

        self._tunnel = tunnel
        # Liveness probe of the stats API (may be absent on some servers;
        # a running tunnel alone still means the connection works).
        client = Hysteria2Client(
            host=server.host,
            api_port=server.api_port,
            username=server.username,
            password=server.password,
            timeout=4.0,
        )
        ok = client.check_alive()
        GLib.idle_add(self._apply_system_proxy)
        GLib.idle_add(self._finish_connect_check, server, True, None)

    def _on_system_proxy_toggled(self, row, _pspec):
        set_system_proxy(row.get_active())

    def _apply_system_proxy(self):
        """Point GNOME at the tunnel (worker-thread safe; GSettings is)."""
        if not get_system_proxy():
            return
        try:
            system_proxy.apply_proxy(self._tunnel.socks_port)
        except Exception as exc:
            print(f'system proxy apply failed: {exc}')

    def _revert_system_proxy(self):
        if not system_proxy.has_snapshot():
            return
        try:
            system_proxy.restore_proxy()
        except Exception as exc:
            print(f'system proxy restore failed: {exc}')

    @staticmethod
    def _is_auth_failure(err) -> bool:
        """True when the startup error was an auth rejection (HTTP 40x)."""
        return bool(err) and 'rejected the login' in err

    def _stop_connection(self):
        """Stop the tunnel process (worker-thread safe)."""
        tunnel = self._tunnel
        self._tunnel = None
        if tunnel is not None:
            tunnel.stop()
            GLib.idle_add(self._revert_system_proxy)

    @staticmethod
    def _describe_startup_failure(tunnel) -> str:
        """Translate the client's log into a human-readable reason."""
        log = '\n'.join(tunnel.log_tail)
        lowered = log.lower()
        # Strip ANSI colour codes so pattern matching sees plain text.
        import re
        plain = re.sub(r'\x1b\[[0-9;]*m', '', log).lower()
        if 'no such host' in plain or 'name or service not known' in plain \
                or 'temporary failure in name resolution' in plain:
            return _('Server address could not be resolved. Check the '
                     'hostname for typos and your internet connection.')
        if 'connection refused' in plain:
            return _('Connection refused. The server may be offline, or the '
                     'port in the server settings is wrong.')
        if 'network is unreachable' in plain or 'no route to host' in plain \
                or 'connect: network' in plain:
            return _('Server unreachable: no network route to it. Check '
                     'your internet connection.')
        if 'i/o timeout' in plain or 'connection timed out' in plain \
                or 'timeout exceeded' in plain:
            return _('Server did not respond in time. It may be offline, '
                     'blocked by your ISP, or the port may be wrong.')
        if 'authentication error' in lowered or 'status code: 404' in plain \
                or 'status code: 401' in plain or 'status code: 403' in plain:
            return _('Server rejected the login. The password may be wrong, '
                     'or the server has reached its connection limit '
                     '(another client may already be using it).')
        if 'no recent network activity' in lowered or 'timeout' in lowered:
            return _('Server did not respond. Check the address and port, '
                     'or try again later.')
        if 'tls' in lowered and ('handshake' in lowered or 'certificate' in lowered):
            return _('TLS connection failed. Try enabling "insecure" in '
                     'the server config.')
        if 'bind' in lowered or 'address already in use' in lowered:
            return _('Local proxy port is already in use by another '
                     'application.')
        if 'invalid config' in plain:
            return _('Invalid server configuration. Check the server '
                     'settings (JSON).')
        return _('The VPN client exited unexpectedly during startup. '
                 'Check verbose logging for details.')

    def _finish_connect_check(self, server, ok, err):
        if self._state != 'connecting':
            return False  # user already disconnected / switched away
        if not ok:
            self.state = 'disconnected'
            self._stop_connection()
            self._show_error(
                _('Could not reach %s') % server.name,
                err or _('Server is unreachable'))
        else:
            self.state = 'connected'
            self._start_traffic_polling()
        return False

    def _poll_traffic_once(self, client):
        try:
            stats = client.get_traffic()
            GLib.idle_add(self._show_traffic, stats)
        except Hysteria2Error as exc:
            print(f'traffic poll failed: {exc}')
        return False

    def _start_traffic_polling(self):
        server = self._server
        client = Hysteria2Client(
            host=server.host,
            api_port=server.api_port,
            username=server.username,
            password=server.password,
            timeout=4.0,
        )

        def tick():
            if self._state != 'connected':
                self._traffic_timer_id = None
                return False
            threading.Thread(
                target=self._poll_traffic_once,
                args=(client,), daemon=True).start()
            return True

        self._stop_traffic_polling()
        self._traffic_timer_id = GLib.timeout_add_seconds(5, tick)

    def _stop_traffic_polling(self):
        if self._traffic_timer_id is not None:
            GLib.source_remove(self._traffic_timer_id)
            self._traffic_timer_id = None

    def _show_traffic(self, stats):
        title = _('Connected — ↓ {down} ↑ {up}').format(
            down=_fmt_bytes(stats.rx), up=_fmt_bytes(stats.tx))
        self.server_row.set_tooltip_text(title)
        return False

    def _show_error(self, title, detail):
        dlg = Adw.AlertDialog(title=title, body=detail or '')
        dlg.add_response('ok', _('OK'))
        dlg.present(self)


def _fmt_bytes(n):
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if n < 1024 or unit == 'TiB':
            return f'{n:.1f} {unit}' if unit != 'B' else f'{n} B'
        n /= 1024.0
