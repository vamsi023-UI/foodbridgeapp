"""Development entry point for FoodBridge.

Run with:
    python run.py

For the Flask CLI:
    flask --app run.py run
"""

from __future__ import annotations

import os

from app import create_app

app = create_app()


if __name__ == "__main__":
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_PORT", "5000"))
    app.run(host=host, port=port, debug=bool(app.config.get("DEBUG")))
