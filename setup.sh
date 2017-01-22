#!/bin/sh
# macOS counterpart: NOT RUNTIME-VERIFIED until executed on a Mac.
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
mode=${1:-online}
[ "$mode" = online ] || [ "$mode" = offline ] || { echo "Usage: ./setup.sh [offline]"; exit 2; }
case $(uname -m) in
  x86_64) target=macos-x64 ;;
  arm64) target=macos-arm64 ;;
  *) echo "Unsupported Mac architecture: $(uname -m)"; exit 1 ;;
esac
manifest="runtime.$target.manifest"
lock="requirements.$target.lock"
[ -f "$lock" ] || { echo "Missing complete lockfile: $lock"; exit 1; }
IFS='|' read -r archive_name archive_url archive_hash < "$manifest"
runtime_root=.tools/python-3.14
python="$runtime_root/$target/python/bin/python3"
mkdir -p .tools/cache/runtime "$runtime_root" .runtime
archive=".tools/cache/runtime/$archive_name"
if [ ! -x "$python" ]; then
  if [ ! -f "$archive" ]; then
    [ "$mode" != offline ] || { echo "Missing runtime artifact: $archive_name"; exit 1; }
    curl -fL "$archive_url" -o "$archive"
  fi
  actual=$(shasum -a 256 "$archive" | awk '{print $1}')
  [ "$actual" = "$archive_hash" ] || { echo "Bad SHA-256 for $archive_name"; exit 1; }
  tar -tzf "$archive" | while IFS= read -r name; do
    case "/$name/" in *"/../"*|*"/./"*) echo "Unsafe archive member: $name"; exit 1;; esac
    case "$name" in /*|[A-Za-z]:*) echo "Unsafe archive member: $name"; exit 1;; esac
  done
  tar -tvzf "$archive" | while IFS= read -r line; do
    case "$line" in [-d]*) ;; *) echo "Unsafe archive member type: $line"; exit 1;; esac
  done
  staging="$runtime_root/.staging-$target"
  rm -rf "$staging"
  mkdir -p "$staging"
  tar -xzf "$archive" -C "$staging"
  "$staging/python/bin/python3" scripts/probe.py > "$staging/probe.json"
  mv "$staging" "$runtime_root/$target"
else
  "$python" scripts/probe.py > "$runtime_root/$target/probe.json"
fi
wheel_dir=".tools/cache/wheels/$target"
mkdir -p "$wheel_dir"
while IFS= read -r line; do
  case "$line" in
    '# artifact|'*)
      artifact=${line#\# artifact|}
      IFS='|' read -r filename url expected <<EOF
$artifact
EOF
      wheel="$wheel_dir/$filename"
      if [ ! -f "$wheel" ]; then
        [ "$mode" != offline ] || { echo "Missing wheel artifact: $filename"; exit 1; }
        curl -fL "$url" -o "$wheel"
      fi
      actual=$(shasum -a 256 "$wheel" | awk '{print $1}')
      [ "$actual" = "$expected" ] || { echo "Bad SHA-256 for $filename"; exit 1; }
      ;;
  esac
done < "$lock"
if [ ! -x .venv/bin/python ]; then "$python" -m venv .venv; fi
.venv/bin/python -m pip install --no-index --find-links "$wheel_dir" --require-hashes -r "$lock"
if [ ! -f .runtime/sample.db ]; then .venv/bin/python -m pem --init-sample --data-dir .runtime; fi
MPLCONFIGDIR=.runtime/matplotlib .venv/bin/python -m pem --sample --smoke --data-dir .runtime
echo "Setup finished. Your ledger.db was not touched."
