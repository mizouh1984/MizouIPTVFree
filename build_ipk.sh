#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-1.5.0}"
PKG_NAME="enigma2-plugin-extensions-mizouiptvfree"
BUILD_DIR="$(mktemp -d)"
trap 'rm -rf "$BUILD_DIR"' EXIT

mkdir -p "$BUILD_DIR/CONTROL"
mkdir -p "$BUILD_DIR/usr/lib/enigma2/python/Plugins/Extensions/MizouIPTVFree"

cp -r MizouIPTVFree/* "$BUILD_DIR/usr/lib/enigma2/python/Plugins/Extensions/MizouIPTVFree/"
rm -rf "$BUILD_DIR/usr/lib/enigma2/python/Plugins/Extensions/MizouIPTVFree/__pycache__" \
       "$BUILD_DIR/usr/lib/enigma2/python/Plugins/Extensions/MizouIPTVFree/plugin_banner.png"

cat > "$BUILD_DIR/CONTROL/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: extra
Priority: optional
Architecture: all
Maintainer: Mizou1984
Description: MizouIPTVFree - Auto-discover, check, OTA-update, and export Xtream & M3U IPTV playlists
EOF

cat > "$BUILD_DIR/CONTROL/postinst" <<'EOF'
#!/bin/sh
if [ ! -f /etc/enigma2/iptv_sources.json ]; then
    cp /usr/lib/enigma2/python/Plugins/Extensions/MizouIPTVFree/sources.json /etc/enigma2/iptv_sources.json
fi
if [ -d /usr/lib/enigma2/python/Plugins/Extensions/MizouIPTVHub ]; then
    rm -rf /usr/lib/enigma2/python/Plugins/Extensions/MizouIPTVHub
fi
echo "MizouIPTVFree installed successfully. Please restart Enigma2 GUI."
exit 0
EOF
chmod 755 "$BUILD_DIR/CONTROL/postinst"

cat > "$BUILD_DIR/CONTROL/prerm" <<'EOF'
#!/bin/sh
rm -rf /usr/lib/enigma2/python/Plugins/Extensions/MizouIPTVFree/__pycache__
exit 0
EOF
chmod 755 "$BUILD_DIR/CONTROL/prerm"

OUT_IPK="${PKG_NAME}_${VERSION}_all.ipk"

python3 - "$BUILD_DIR" "$OUT_IPK" <<'PY'
import io, os, sys, tarfile, time

bdir, out_ipk = sys.argv[1], sys.argv[2]

def add_dir(tf, root_dir, skip_top=None):
    for cur, dirs, files in os.walk(root_dir):
        rel_cur = os.path.relpath(cur, root_dir)
        if skip_top and rel_cur.split(os.sep)[0] == skip_top:
            continue
        for fname in sorted(files):
            fpath = os.path.join(cur, fname)
            rel = os.path.relpath(fpath, root_dir)
            info = tarfile.TarInfo(name="./" + rel.replace(os.sep, "/"))
            data = open(fpath, "rb").read()
            info.size = len(data)
            info.mode = 0o755 if fname in ("postinst", "prerm") else 0o644
            info.mtime = int(time.time())
            info.uid = 0; info.gid = 0; info.uname = "root"; info.gname = "root"
            tf.addfile(info, io.BytesIO(data))

ctrl_buf = io.BytesIO()
with tarfile.open(fileobj=ctrl_buf, mode="w:gz", format=tarfile.GNU_FORMAT) as tf:
    add_dir(tf, os.path.join(bdir, "CONTROL"))

data_buf = io.BytesIO()
with tarfile.open(fileobj=data_buf, mode="w:gz", format=tarfile.GNU_FORMAT) as tf:
    add_dir(tf, bdir, skip_top="CONTROL")

def ar_entry(name, data):
    now = int(time.time())
    header = f"{name:<16}{now:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n".encode("ascii")
    pad = b"\n" if len(data) % 2 == 1 else b""
    return header + data + pad

with open(out_ipk, "wb") as f:
    f.write(b"!<arch>\n")
    f.write(ar_entry("debian-binary", b"2.0\n"))
    f.write(ar_entry("control.tar.gz", ctrl_buf.getvalue()))
    f.write(ar_entry("data.tar.gz", data_buf.getvalue()))

print(f"Built {out_ipk} ({os.path.getsize(out_ipk)} bytes)")
PY
