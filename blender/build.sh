#!/bin/sh
# Odtwarza całą scenę: model, wypalone światło, plik .blend i rendery kontrolne (w kontenerze bez karty graficznej nawet 50 minut).
# Próba bez ruszania gotowych plików: DIORAMA_WYNIK=build/proba blender/build.sh
set -e
cd "$(dirname "$0")/.."
blender -b --factory-startup --python-exit-code 1 -P blender/scene.py
blender -b "${DIORAMA_WYNIK:-wynik}/diorama.blend" --python-exit-code 1 -P blender/render.py -- "$@"
