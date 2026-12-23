#!/bin/bash
set -euo pipefail
superset db upgrade
superset init
python /opt/orp-auth/bootstrap.py
exec gunicorn --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:8088 'superset.app:create_app()'
