"""Flask extension instances shared across the application factory."""

from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect

# The database and migration objects are initialized in create_app().
# No tables are created in Phase 1.
db = SQLAlchemy()
migrate = Migrate()

# Session-based authentication and CSRF protection for Phase 3.
login_manager = LoginManager()
csrf = CSRFProtect()
