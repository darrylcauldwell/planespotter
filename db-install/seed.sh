#!/bin/sh
# psql and import.py both connect with libpq's PG* environment variables, which name the server.
set -e

psql -v ON_ERROR_STOP=1 -q -f /seed/init.sql
python3 /seed/import.py
