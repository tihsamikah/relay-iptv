#!/bin/bash
set -eu
cd "$(dirname "$0")"
./build.sh
exec /usr/bin/python manage_install.py --install
