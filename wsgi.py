"""生产入口。

    waitress-serve --host=0.0.0.0 --port=5000 wsgi:app
"""

from __future__ import annotations

from app import create_app

app = create_app()
