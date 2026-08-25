pkgdatadir = get_option('prefix') / get_option('datadir') / meson.project_name()
moduledir = pkgdatadir / 'vpn'
gnome = import('gnome')

gnome.compile_resources('vpn',
  'vpn.gresource.xml',
  gresource_bundle: true,
  install: true,
  install_dir: pkgdatadir,
)

python = import('python')

conf = configuration_data()
conf.set('PYTHON', python.find_installation('python3').full_path())
conf.set('VERSION', meson.project_version())
conf.set('localedir', get_option('prefix') / get_option('datadir') / 'vpn' / 'locale')
conf.set('pkgdatadir', pkgdatadir)

configure_file(
  input: 'vpn.in',
  output: 'vpn',
  configuration: conf,
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'r-xr-xr-x'
)

vpn_sources = [
  '__init__.py',
  'main.py',
  'window.py',
  'server_picker.py',
  'add_server.py',
  'server_config.py',
  'server_config_editor.py',
  'link_parser.py',
  'servers.py',
  'connection.py',
  'system_proxy.py',
]
install_data(vpn_sources, install_dir: moduledir)

hysteria2_api_sources = [
  'hysteria2_api/__init__.py',
  'hysteria2_api/client.py',
  'hysteria2_api/exceptions.py',
  'hysteria2_api/models.py',
]

install_data(hysteria2_api_sources,
  install_dir: moduledir / 'hysteria2_api')
