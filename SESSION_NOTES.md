# Контекст сессии VPN (2026-08-25, вечер) — продолжить отсюда

## Сделано
- Исправлен баг «bundle без переводов»: glib-пресет i18n.gettext клал
  vpn.mo в share/runtime/locale/<lang>/... → отдельный extension-коммит
  .Locale, которого нет в одиночном bundle.
  Фикс: po/meson.build и src/meson.build теперь ставят локали в
  <prefix>/share/vpn/locale, vpn.in биндит именно его.
- Проверено: внутри flatpak /app/share/vpn/locale/ru/LC_MESSAGES/vpn.mo
  есть (92 записи), --help на русском.
- Пересобран ~/Загрузки/ru.dlos.Vpn.flatpak (в ostree-коммите виден vpn.mo).

## Изменения НЕ закоммичены
- po/meson.build, src/meson.build — закоммитить.

## Идеи дальше
- Проверить установку bundle через GNOME Software начисто.
