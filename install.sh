#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
cd "$(dirname "$0")"
./build.sh
exec /usr/bin/python manage_install.py --install
