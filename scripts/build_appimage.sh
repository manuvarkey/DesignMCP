#!/bin/sh
set -eu

scripts=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(dirname -- "$scripts")
binary="$root/dist/DesignMCP"
tool=${APPIMAGETOOL:-appimagetool}

if [ "$(uname -s)" != Linux ] || [ ! -x "$binary/DesignMCP" ]; then
    echo "Run scripts/build_binary.py on Linux before building the AppImage." >&2
    exit 1
fi
if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Put appimagetool on PATH or set APPIMAGETOOL to its path." >&2
    exit 1
fi

stage=$(mktemp -d "$root/dist/.appimage-build.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
appdir="$stage/DesignMCP.AppDir"
mkdir -p "$appdir/usr/lib"
cp -Rp -- "$binary" "$appdir/usr/lib/DesignMCP"
cp -- "$scripts/design-mcp.desktop" "$scripts/design-mcp.png" "$appdir"
ln -s design-mcp.png "$appdir/.DirIcon"
cat >"$appdir/AppRun" <<'RUN'
#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$here/usr/lib/DesignMCP/DesignMCP" "$@"
RUN
chmod +x "$appdir/AppRun"
ARCH=${ARCH:-$(uname -m)}
export ARCH
output="$root/dist/DesignMCP-$ARCH.AppImage"
pending="$stage/DesignMCP-$ARCH.AppImage"
set -- --no-appstream
if [ -n "${APPIMAGE_RUNTIME:-}" ]; then
    set -- "$@" --runtime-file "$APPIMAGE_RUNTIME"
fi
APPIMAGE_EXTRACT_AND_RUN=1 "$tool" "$@" "$appdir" "$pending"
chmod +x "$pending"
mv -f -- "$pending" "$output"
printf '%s\n' "$output"
