"""WSGI entry point for production servers such as Waitress or Gunicorn."""

from app import create_app

app = create_app()

# uWSGI-based hosts (including alwaysdata's Python WSGI site type) look for
# the conventional ``application`` callable. Keep both names available.
application = app
