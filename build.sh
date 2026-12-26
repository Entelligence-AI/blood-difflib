#!/bin/sh
# Build the shared library next to the Python module.
set -eu
cd "$(dirname "$0")"
blood build blood_difflib --release --opt 3 --emit cdylib -o python/libblood_difflib.so
