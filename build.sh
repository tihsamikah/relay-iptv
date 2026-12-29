#!/bin/bash
set -eu
cd "$(dirname "$0")"
gcc -std=c11 -O2 -Wall -shared -fPIC video.c -o video.so.new $(pkg-config --cflags --libs mpv epoxy)
mv video.so.new video.so
