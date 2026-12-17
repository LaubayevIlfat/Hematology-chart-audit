#!/bin/sh
cd "$(dirname "$0")"
( sleep 2; (xdg-open http://127.0.0.1:8765 || open http://127.0.0.1:8765) >/dev/null 2>&1 ) &
python3 server.py
