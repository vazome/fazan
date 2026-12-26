#!/bin/bash
# Renders the film for light and dark pages, and a still of each: ../../assets/film{,-dark}.{avif,png}. Needs ffmpeg with libaom.
# film.sh [FOLDER]: write there instead, to try something out.
set -e
cd "$(dirname "$0")"
to="$(realpath "${1:-../../assets}")"
still=264 # the frame shown to people who asked their system for less motion

look() { # NAME DARK
  local frames="out/${1:?}"
  rm -rf "./out/${1:?}"
  pnpm exec remotion render out/bundle Film "$frames" --sequence --props="{\"dark\":$2}" --concurrency=6 --log=error
  # Full colour resolution keeps the red text sharp; the tags stop browsers from guessing the colours.
  ffmpeg -loglevel error -y -framerate 60 -pattern_type glob -i "$frames/*.png" -vf "scale=out_color_matrix=bt709:out_range=pc,format=yuv444p" \
    -color_range pc -colorspace bt709 -color_primaries bt709 -color_trc iec61966-2-1 -c:v libaom-av1 -crf 30 -cpu-used 5 -row-mt 1 -tiles 2x2 -loop 0 -f avif "$to/$1.avif"
  cp "$(find "$frames" -name '*.png' | sort | sed -n "$((still + 1))p")" "$to/$1.png"
}

pnpm exec remotion bundle src/index.tsx --out-dir out/bundle --log=error > /dev/null
look film false & light=$!
look film-dark true & dark=$!
wait $light
wait $dark
