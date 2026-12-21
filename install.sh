#!/bin/sh
# One-line installer for MizouIPTVFree (Enigma2)
REPO="mizouh1984/MizouIPTVFree"
TMP_IPK="/tmp/mizouiptvfree_latest.ipk"

echo "Checking latest MizouIPTVFree version..."
API_URL="https://api.github.com/repos/${REPO}/releases/latest"
DL_URL=$(wget -qO- "$API_URL" | grep -o '"browser_download_url": *"[^"]*\.ipk"' | head -n 1 | cut -d'"' -f4)

if [ -z "$DL_URL" ]; then
    echo "No Release asset found, falling back to version.json..."
    DL_URL=$(wget -qO- "https://raw.githubusercontent.com/${REPO}/main/version.json" | grep -o '"raw_ipk_url": *"[^"]*\.ipk"' | head -n 1 | cut -d'"' -f4)
fi

if [ -z "$DL_URL" ]; then
    VER=$(wget -qO- "https://raw.githubusercontent.com/${REPO}/main/version" | tr -d '[:space:]')
    if [ -n "$VER" ]; then
        DL_URL="https://raw.githubusercontent.com/${REPO}/main/enigma2-plugin-extensions-mizouiptvfree_${VER}_all.ipk"
    fi
fi

if [ -z "$DL_URL" ]; then
    echo "ERROR: Could not locate the .ipk download URL in ${REPO}."
    exit 1
fi

echo "Downloading: $DL_URL"
wget -qO "$TMP_IPK" "$DL_URL" || { echo "Download failed!"; exit 1; }
opkg install --force-reinstall "$TMP_IPK"
rm -f "$TMP_IPK"
echo "Done! Please restart Enigma2 GUI."
