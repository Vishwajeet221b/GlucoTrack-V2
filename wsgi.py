#!/usr/bin/env python3
"""Production WSGI entry point.

Used by gunicorn (Render, Railway, Fly.io, a VPS, ...):

    gunicorn --bind 0.0.0.0:$PORT wsgi:app

``run.py`` remains the entry point for local development with the
auto-reloading dev server; this module is the one production process
managers should import.
"""

from __future__ import annotations

import os

from app import create_app

app = create_app(os.environ.get("GLUCOTRACK_CONFIG", "production"))
