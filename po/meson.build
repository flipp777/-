# Install .mo into our own app directory instead of the shared localedir.
# The glib preset puts mo files under share/runtime/locale/<lang>/... inside
# Flatpak builds — that data goes into the separate .Locale extension commit,
# which a standalone .flatpak bundle does NOT carry, so translations were
# missing when installing from a bundle. Keeping them under share/vpn/locale
# guarantees they ship inside the app itself.
i18n.gettext(
    'vpn',
    preset: 'glib',
    install_dir: get_option('prefix') / get_option('datadir') / 'vpn' / 'locale',
)
