#!/bin/bash
# Draws everything again: ../assets/*.svg and *.png, and sheet.html (the overview). Needs uv and Chrome or Chromium.
set -e
cd "$(dirname "$0")"
uv run --no-project --with fonttools --with skia-pathops python build.py
uv run --no-project python sheet.py
uv run --no-project --with fonttools --with skia-pathops python readme.py
./shot.sh "$PWD/../assets/icon.svg" "$PWD/../assets/icon-512.png" 512 512
./shot.sh "$PWD/social.svg" "$PWD/../assets/social.png" 1280 640
