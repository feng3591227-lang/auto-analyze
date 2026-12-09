"""开发入口。

    python run.py
    flask --app run init-db
    flask --app run seed-admin
"""

from __future__ import annotations

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=(app.config.get("FLASK_ENV") != "production"))
