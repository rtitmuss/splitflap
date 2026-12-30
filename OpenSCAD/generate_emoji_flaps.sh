#!/bin/bash
# Two prints, with one STL for each color. Load the colors of a print together in the
# slicer as a multi-part object.

mkdir -p stl/emoji

generate() {
    PRINT=$1
    shift
    for COLOR in "$@"
    do
        OpenSCAD -o stl/emoji/flap_emoji_${PRINT}_${COLOR}.stl emoji_flaps.scad \
            -D PRINT=${PRINT} -D COLOR='"'${COLOR}'"' &
    done
    wait
}

generate 0 black yellow red
generate 1 black yellow white blue
