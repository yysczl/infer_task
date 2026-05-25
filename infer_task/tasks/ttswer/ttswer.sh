#!/bin/sh

set -ex

echo "running ttswer, params: $*'"
python /home/homework/PolyFlow/src/polyflow/bin/evaluator.py $@