#!/usr/bin/env bash
# build.sh — Run during Render build phase to install deps and init DB
set -e

pip install -r requirements.txt

echo "Running database seed..."
python seed.py

echo "Build complete."
