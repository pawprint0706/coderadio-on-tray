#!/usr/bin/env bash
# Build on Ubuntu 24.04 for the release baseline. Python and mpv are bundled.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

case "$(uname -m)" in
  x86_64) ARCH=x86_64 ;;
  aarch64) ARCH=arm64 ;;
  *) echo "Unsupported Linux release architecture: $(uname -m)" >&2; exit 1 ;;
esac

if [[ -z "${PYTHON:-}" ]]; then
  PYTHON="$ROOT/.venv/bin/python"
  [[ -x "$PYTHON" ]] || python3 -m venv "$ROOT/.venv"
fi
MPV="$(command -v mpv)"
"$PYTHON" -m pip install -q -e '.[dev]'
VERSION=$("$PYTHON" -c 'from coderadio_tray import __version__; print(__version__)')

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
"$PYTHON" -m PyInstaller --noconfirm --clean --distpath "$scratch" \
  --workpath "$scratch/build" packaging/coderadio_tray.spec
bundle="$scratch/CodeRadioTray"

package_for() {
  local path owners
  path=$(realpath "$1")
  owners=$(dpkg-query -S -- "$path" 2>/dev/null) || owners=
  if [[ -z "$owners" && "$path" == /usr/* ]]; then
    # Ubuntu's merged /usr can leave dpkg records under /lib instead.
    owners=$(dpkg-query -S -- "${path#/usr}" 2>/dev/null) || owners=
  fi
  if [[ -z "$owners" ]]; then
    echo "No installed Ubuntu package owns $path" >&2
    return 1
  fi
  printf '%s\n' "${owners%%: *}"
}

mkdir -p "$bundle/mpv/lib" "$bundle/mpv/licenses"
install -m 755 "$MPV" "$bundle/mpv/mpv.bin"
ldd "$MPV" > "$scratch/mpv.ldd"
if grep -F 'not found' "$scratch/mpv.ldd" >&2; then
  exit 1
fi
player_package=$(package_for "$MPV")
declare -A packages=(["$player_package"]=1)
while read -r soname library; do
  package=$(package_for "$library")
  # Use the host libc and ELF loader. Only bundle mpv's other dependencies.
  [[ "${package%%:*}" == libc6 ]] && continue
  cp -L -- "$library" "$bundle/mpv/lib/$soname"
  packages["$package"]=1
done < <(awk '$2 == "=>" && $3 ~ /^\// {print $1, $3}' "$scratch/mpv.ldd")

cat > "$bundle/mpv/mpv" <<'SH'
#!/bin/sh
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
# PyInstaller prepends its own libraries; mpv needs the libraries shipped here.
export LD_LIBRARY_PATH="$here/lib${LD_LIBRARY_PATH_ORIG:+:$LD_LIBRARY_PATH_ORIG}"
exec "$here/mpv.bin" "$@"
SH
chmod +x "$bundle/mpv/mpv"

dpkg-query -W -f='${binary:Package}\t${Version}\t${source:Package}\t${source:Version}\n' \
  "${!packages[@]}" | sort > "$scratch/mpv-packages"
{
  printf 'Binary package\tVersion\tUbuntu source package\tSource version\tSource URL\n'
  while IFS=$'\t' read -r package version source source_version; do
    cp -L "/usr/share/doc/${package%%:*}/copyright" "$bundle/mpv/licenses/${package%%:*}.copyright"
    printf '%s\t%s\t%s\t%s\thttps://launchpad.net/ubuntu/+source/%s/%s\n' \
      "$package" "$version" "$source" "$source_version" "$source" "$source_version"
  done < "$scratch/mpv-packages"
} > "$bundle/mpv/licenses/sources.tsv"

cp docs/linux-best-effort.md "$bundle/README-Linux.md"
env -u LD_LIBRARY_PATH_ORIG "$bundle/mpv/mpv" --version | sed -n '1p'
QT_QPA_PLATFORM=offscreen "$bundle/CodeRadioTray" --help

mkdir -p dist
archive="dist/CodeRadioTray-$VERSION-linux-$ARCH.tar.gz"
tar -C "$scratch" -czf "$archive" CodeRadioTray
printf 'Linux release: %s\n' "$archive"
