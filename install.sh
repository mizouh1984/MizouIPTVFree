#!/bin/sh
# One-line installer for MizouIPTVFree (Enigma2)
REPO="mizouh1984/MizouIPTVFree"
TMP_IPK="/tmp/mizouiptvfree_latest.ipk"

echo "Downloading latest MizouIPTVFree release..."
API_URL="https://api.github.com/repos/${REPO}/releases/latest"
DL_URL=$(wget -qO- "$API_URL" | grep -o '"browser_download_url": *"[^"]*\.ipk"' | head -n 1 | cut -d'"' -f4)

if [ -z "$DL_URL" ]; then
    echo "ERROR: Could not find an .ipk asset in the latest release of ${REPO}."
    exit 1
fi

wget -qO "$TMP_IPK" "$DL_URL" || { echo "Download failed!"; exit 1; }
opkg install --force-reinstall "$TMP_IPK"
rm -f "$TMP_IPK"
echo "Done! Please restart Enigma2 GUI."
