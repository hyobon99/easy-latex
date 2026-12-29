#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
if [ "$(uname -s)" != Darwin ]; then
    printf '%s\n' "Run this script on the Mac where the app will be built." >&2
    exit 1
fi
unset PYTHONHOME PYTHONPATH
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
if [ -n "${RS_PYTHON:-}" ]; then
    exec "$RS_PYTHON" -B tools/build.py "$@"
fi
for ver in 3.14 3.13; do
    for py in "$(command -v "python$ver" || true)" "/opt/homebrew/bin/python$ver" "/usr/local/bin/python$ver" "/Library/Frameworks/Python.framework/Versions/$ver/bin/python$ver"; do
        if [ -n "$py" ] && [ -x "$py" ]; then
            exec "$py" -B tools/build.py "$@"
        fi
    done
done
printf '%s\n' "Install standard CPython 3.13 or 3.14, or specify RS_PYTHON." >&2
exit 1
