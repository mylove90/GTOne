#!/usr/bin/env bash
# Build framework_patched_xos16.jar only (the Infinix GT 30 Pro / XOS 16 camera guard jar for the pixelos-a16 set),
# using the exact recipe of scripts/make-a16-set.sh (A16_XOS_CAMERA=1, lines 137-169) WITHOUT rebuilding the rest
# of the set:
#   - start from pixelos-a16's published framework_patched.jar (One UI 8 framework with a16_connectivity_compat already)
#   - restore the camera binder classes from the PixelOS 17 (pixelos17-onyx) image's framework.jar (already decoded with -r)
#   - apply a16_camera.py with ONEOS_A16_CAMERA_HOST=xos16 (host_camera_xos16.txt, CameraCompatibilityInfo as int)
#     and the dex move when ICameraService$Stub$Proxy's dex is over 65,500 method ids (a16-dex-move.py)
#   - repack only the changed dex files (STORED) via scripts/patch-built-jar.sh (also runs dex-container-fix.py).
#
# Usage:
#   APKTOOL=/path/apktool_3.0.3.jar [BT=/android/sdk/build-tools/36.0.0] \
#     scripts/build-xos16-camera-jar.sh <base framework_patched.jar> <image framework.jar> <out jar> [dist dir]
#
# With <dist dir>: copies the jar to <dist dir>/<sha256> (the release asset name SetDownloader downloads) and writes
# <dist dir>/build.env with JAR_SHA256, JAR_BYTES, JAR_ASSET.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
if [ "$#" -lt 3 ] || [ "$#" -gt 4 ]; then
    echo "Usage: $0 <base framework_patched.jar> <image framework.jar> <out jar> [dist dir]" >&2
    exit 2
fi
BASE_JAR=$(realpath "$1")
IMG_FW=$(realpath "$2")
OUT_JAR="$3"
DIST_DIR="${4:-}"
mkdir -p "$(dirname "$OUT_JAR")"
OUT_JAR=$(realpath -m "$OUT_JAR")

APKTOOL="${APKTOOL:-}"
[ -n "$APKTOOL" ] && [ -f "$APKTOOL" ] || { echo "APKTOOL must point to apktool 3.0.3 jar" >&2; exit 2; }
APKTOOL=$(realpath "$APKTOOL")

BT="${BT:-}"
if [ -z "$BT" ]; then
    SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
    [ -n "$SDK" ] || { echo "Set BT or ANDROID_HOME (needs build-tools with dexdump)" >&2; exit 2; }
    BT=$(ls -d "$SDK"/build-tools/* 2>/dev/null | sort -V | tail -n 1 || true)
fi
[ -n "$BT" ] && [ -x "$BT/dexdump" ] || { echo "dexdump not executable in BT='${BT:-}'" >&2; exit 2; }

for tool in java python3 unzip zip curl sha256sum; do
    command -v "$tool" >/dev/null 2>&1 || { echo "missing required tool: $tool" >&2; exit 2; }
done

VER=$(java -jar "$APKTOOL" --version 2>/dev/null | tr -d '[:space:]')
echo "apktool version: $VER"
[ "$VER" = "3.0.3" ] || echo "::warning::Expected apktool 3.0.3, got $VER"

WORK=$(mktemp -d "${TMPDIR:-/tmp}/xos16cam.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

echo "== decode image framework.jar (with -r, as make-a16-set.sh)"
java -jar "$APKTOOL" d -q -f -r -o "$WORK/fw_img" "$IMG_FW"

PROXY='android/hardware/ICameraService$Stub$Proxy.smali'
PROXY_DIR=$(cd "$WORK/fw_img" && ls -d smali*/"$PROXY" 2>/dev/null | cut -d/ -f1 || true)
case "$PROXY_DIR" in
    smali*) ;;
    *) echo "ICameraService\$Stub\$Proxy not found in one smali dir of image framework.jar (got '$PROXY_DIR')" >&2; exit 1 ;;
esac
case "$PROXY_DIR" in
    *[!A-Za-z0-9_]*) echo "unexpected PROXY_DIR '$PROXY_DIR'" >&2; exit 1 ;;
esac

rm -rf "$WORK/dx" && mkdir -p "$WORK/dx"
unzip -q -o "$BASE_JAR" 'classes*.dex' -d "$WORK/dx"

mids() {
    v=$("$BT/dexdump" -f "$WORK/dx/$1" 2>/dev/null | sed -n 's/^[[:space:]]*method_ids_size[[:space:]]*:[[:space:]]*//p' | head -n 1 | tr -d '[:space:]' || true)
    case "$v" in
        ''|*[!0-9]*) echo "0" ;;
        *) echo "$v" ;;
    esac
}

PROXY_DEX="$(echo "$PROXY_DIR" | sed 's/^smali_//; s/^smali$/classes/').dex"
[ -f "$WORK/dx/$PROXY_DEX" ] || { echo "expected dex $PROXY_DEX missing from base framework_patched.jar" >&2; exit 1; }
PMIDS=$(mids "$PROXY_DEX")
echo "proxy class in image smali dir: $PROXY_DIR ($PROXY_DEX has $PMIDS method ids)"
if [ "$PMIDS" -le 0 ]; then
    echo "could not read method_ids_size of $PROXY_DEX via dexdump" >&2
    exit 1
fi

CAMERA_CHAIN="$ROOT/switcher/patches/a16_camera.py"
A16_MOVE=""
if [ "$PMIDS" -gt 65500 ]; then
    ROOMY=$(for d in "$WORK"/dx/classes*.dex; do echo "$(mids "$(basename "$d")") $(basename "$d" .dex)"; done | sort -n | head -n 1 | cut -d' ' -f2)
    RMIDS=$(mids "$ROOMY.dex")
    A16_MOVE="$PROXY:$(echo "$ROOMY" | sed 's/^classes$/smali/; s/^classes/smali_classes/')"
    CAMERA_CHAIN="$CAMERA_CHAIN $ROOT/scripts/a16-dex-move.py"
    echo "$PROXY_DEX has $PMIDS method ids (>65500); moving camera Proxy to $ROOMY.dex ($RMIDS method ids) via a16-dex-move.py"
fi
export A16_MOVE

echo "== build framework_patched_xos16.jar via patch-built-jar.sh (a16_camera.py host xos16)"
APKTOOL="$APKTOOL" A16_CHAIN="$CAMERA_CHAIN" ONEOS_CAMERA_ORIG_DECODED="$WORK/fw_img" ONEOS_A16_CAMERA_HOST=xos16 \
    sh "$ROOT/scripts/patch-built-jar.sh" "$BASE_JAR" "$ROOT/scripts/a16-patch-chain.py" "$OUT_JAR"

python3 - "$OUT_JAR" <<'PY'
import sys, zipfile
p = sys.argv[1]
with zipfile.ZipFile(p) as z:
    if z.testzip() is not None:
        raise SystemExit("output jar failed ZIP integrity check")
    dexes = [n for n in z.namelist() if n.startswith("classes") and n.endswith(".dex")]
    if not dexes or "classes.dex" not in dexes:
        raise SystemExit(f"output jar has no classes*.dex: {dexes}")
    for n in dexes:
        if z.getinfo(n).compress_type != zipfile.ZIP_STORED:
            raise SystemExit(f"{n} is not STORED in output jar")
print(f"ZIP OK: {len(dexes)} stored dex files")
PY

SIZE=$(stat -c %s "$OUT_JAR")
if [ "$SIZE" -le 0 ] || [ "$SIZE" -gt 268435456 ]; then
    echo "output jar size $SIZE outside 1..268435456" >&2
    exit 1
fi
SHA=$(sha256sum "$OUT_JAR" | cut -d' ' -f1)
echo "built framework_patched_xos16.jar: sha256=$SHA bytes=$SIZE"

if [ -n "$DIST_DIR" ]; then
    mkdir -p "$DIST_DIR"
    cp "$OUT_JAR" "$DIST_DIR/$SHA"
    {
        echo "JAR_SHA256=$SHA"
        echo "JAR_BYTES=$SIZE"
        echo "JAR_ASSET=$DIST_DIR/$SHA"
    } > "$DIST_DIR/build.env"
    ls -lh "$DIST_DIR/$SHA"
fi
