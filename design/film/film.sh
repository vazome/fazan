#!/bin/bash
# Renders the film for light and dark pages, and a still of each: ../../assets/film{,-dark}.{avif,png}. Needs gcc, and ffmpeg with libaom.
# film.sh [FOLDER]: write there instead, to try something out. film.sh out/preview --preview [--dark]: a quick MP4 of one theme.
# FILM=Tape ./film.sh out/tape: the second film, src/Tape.tsx, a proposal. It is not in the README.
# Only scenes that changed are drawn again: delete out/cache to draw them all.
set -e
cd "$(dirname "$0")"
node_modules/.bin/remotion browser ensure > /dev/null
exec node render.mjs --cache=out/cache "$@"
