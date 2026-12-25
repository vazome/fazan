#!/bin/bash
# shot.sh IN OUT.png WIDTH HEIGHT: a picture of a page or an SVG. Set CHROME if yours is somewhere else.
C="${CHROME:-$(command -v chromium google-chrome 2>/dev/null | head -1)}"
[ -n "$C" ] || C="$(ls -d ~/.agent-browser/browsers/chrome-*/ | sort -V | tail -1)chrome"
P=$(mktemp -d)
"$C" --headless --hide-scrollbars --user-data-dir="$P" --window-size="$3,$4" --screenshot="$2" "file://$1" >/dev/null 2>&1
rm -rf "$P"
