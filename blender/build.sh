#!/bin/sh
# Odtwarza całą scenę: model, plik .blend i rendery kontrolne.
set -e
cd "$(dirname "$0")/.."
blender -b --factory-startup --python-exit-code 1 -P blender/scene.py
blender -b wynik/diorama.blend --python-exit-code 1 -P blender/render.py -- "$@"
