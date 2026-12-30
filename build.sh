#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
cd "$(dirname "$0")"
gcc -std=c11 -O2 -Wall -shared -fPIC video.c -o video.so.new $(pkg-config --cflags --libs mpv epoxy)
mv video.so.new video.so
