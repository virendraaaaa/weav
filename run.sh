#!/bin/bash

cd "$(dirname "$0")"

if [ ! -d "env" ]; then
    echo "[INFO] Membuat venv..."
    python3 -m venv env
fi

source env/bin/activate

if [ -f "requirements.txt" ]; then
    pip install -r requirements.txt
fi

python bot.py
