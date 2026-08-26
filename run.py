#!/usr/bin/env python3
"""Development entry point.

    python run.py                 # http://127.0.0.1:5000
    PORT=8000 python run.py

For the very first run use ``python manage.py bootstrap`` instead: it creates the
schema, loads the food library and optionally seeds a demo account.
"""

from __future__ import annotations

import os

from app import create_app

app = create_app(os.environ.get("GLUCOTRACK_CONFIG", "development"))

if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", 5000)),
        debug=app.config.get("DEBUG", False),
        use_reloader=os.environ.get("RELOAD", "1") == "1",
    )
