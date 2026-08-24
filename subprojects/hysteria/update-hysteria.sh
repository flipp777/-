#!/bin/bash
# update-hysteria.sh — download a fresh hysteria client binary into the repo.
#
# Usage:
#   ./subprojects/hysteria/update-hysteria.sh [version]
#     version: release tag, e.g. "app/v2.12.2" (default: latest release)
#
# The binary is committed to the repository so that flatpak-builder never
# needs to reach the network for it — important because GitHub may be
# blocked in the country where the package is installed.

set -euo pipefail

REPO="HyNetworks/hysteria"
ASSET="hysteria-linux-amd64"
DEST="$(cd "$(dirname "$0")" && pwd)/$ASSET"

if [[ $# -ge 1 ]]; then
    TAG="$1"
else
    echo "Looking up the latest release tag..."
    TAG="$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" |
        grep -m1 '"tag_name"' | cut -d'"' -f4)"
fi

URL="https://github.com/$REPO/releases/download/$TAG/$ASSET"
echo "Downloading $URL"
curl -fSL --retry 3 -o "$DEST.tmp" "$URL"
chmod +x "$DEST.tmp"
mv "$DEST.tmp" "$DEST"

echo "Installed: $DEST ($("$DEST" version 2>/dev/null | grep -i '^Version' || echo unknown))"
