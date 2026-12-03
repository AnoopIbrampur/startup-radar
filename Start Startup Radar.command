#!/bin/zsh
set -eu
cd -- "${0:A:h}"
if ! command -v python3 >/dev/null || ! python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 11))'; then
  print "Startup Radar requires Python 3.11 or later."
  read -r '?Press Return to close. '
  exit 1
fi
exec python3 app.py --open
