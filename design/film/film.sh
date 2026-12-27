#!/bin/bash
# Renders the film for light and dark pages, and a still of each: ../../assets/film{,-dark}.{avif,png}. Needs gcc, and ffmpeg with libaom.
# film.sh [FOLDER]: write there instead, to try something out. film.sh out/preview --preview [--dark]: a quick MP4 of one theme.
# film.sh ../../assets --apple: film-apple{,-dark}.avif, for Safari, which plays the other two at about 5 pictures a second.
# film.sh ../../assets --video [--dark]: film.mp4, 1920 by 1080, for places that take no AVIF.
# FILM=concepts/Dive ./film.sh out/dive: another film than src/Film.tsx. Those kept for later are in ../README.md; Tape, Bird and Stamp are there as sources only.
# Only scenes that changed are drawn again: delete out/cache to draw them all.
set -e
cd "$(dirname "$0")"
node_modules/.bin/remotion browser ensure > /dev/null
exec node render.mjs --cache=out/cache "$@"
