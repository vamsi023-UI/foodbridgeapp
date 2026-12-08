"""Command-line helpers for FoodBridge database operations."""

from __future__ import annotations

import click
from alembic.migration import MigrationContext
from flask import Flask
from flask.cli import with_appcontext
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .auth.validation import (
    normalize_email,
    validate_full_name,
    validate_password,
)
from .extensions import db
from .models import USER_ROLES, Ngo, User
from .security.rate_limit import purge_expired_throttles
from .security.tokens import purge_expired_tokens
from .seed_data import seed_database


def _database_label() -> str:
    """Return a password-free database identifier."""

    url = db.engine.url
    return url.database or url.render_as_string(hide_password=True)


@click.command("db-check")
@with_appcontext
def db_check_command() -> None:
    """Check the database connection, schema, and migration revision."""

    try:
        with db.engine.connect() as connection:
            dialect = connection.dialect.name
            current_revision = MigrationContext.configure(
                connection
            ).get_current_revision()
            tables = inspect(connection).get_table_names()

            if dialect == "mysql":
                row = connection.execute(
                    text(
                        "SELECT VERSION() AS version, "
                        "DATABASE() AS database_name, "
                        "@@character_set_database AS charset, "
                        "@@collation_database AS collation"
                    )
                ).mappings().one()
                click.echo(f"Server: {row['version']}")
                click.echo(f"Database: {row['database_name']}")
                click.echo(f"Charset: {row['charset']}")
                click.echo(f"Collation: {row['collation']}")
            elif dialect == "sqlite":
                version = connection.execute(
                    text("SELECT sqlite_version()")
                ).scalar_one()
                click.echo(f"Server: SQLite {version}")
                click.echo(f"Database: {_database_label()}")
            else:
                click.echo(f"Server dialect: {dialect}")
                click.echo(f"Database: {_database_label()}")
    except SQLAlchemyError as error:
        raise click.ClickException(
            "Database connection failed "
            f"({error.__class__.__name__}). Check DATABASE_URL and MySQL."
        ) from error

    click.echo(f"Current migration: {current_revision or 'none'}")
    click.echo(
        "Tables: " + (", ".join(tables) if tables else "none (not migrated)")
    )


@click.command("seed")
@with_appcontext
def seed_command() -> None:
    """Insert the frontend's sample records if they are missing."""

    try:
        summary = seed_database()
    except SQLAlchemyError as error:
        raise click.ClickException(
            "Seeding failed "
            f"({error.__class__.__name__}). Run 'flask db upgrade' first."
        ) from error

    for table in (
        "ngos",
        "donations",
        "food_requests",
        "volunteers",
        "ngo_connections",
    ):
        counts = summary.get(table, {"inserted": 0, "existing": 0})
        click.echo(
            f"{table}: {counts['inserted']} inserted, "
            f"{counts['existing']} already present"
        )
    click.echo("Seed complete. Existing records were not overwritten.")


@click.command("create-user")
@click.option(
    "--role",
    type=click.Choice(USER_ROLES, case_sensitive=False),
    default="donor",
    show_default=True,
    help="Account role. Use --role admin for an administrator.",
)
@with_appcontext
def create_user_command(role: str) -> None:
    """Create an account interactively without exposing its password."""

    email_input = click.prompt("Email")
    full_name_input = click.prompt("Full name")
    password = click.prompt(
        "Password",
        hide_input=True,
        confirmation_prompt=True,
    )

    try:
        email = normalize_email(email_input)
        full_name = validate_full_name(full_name_input)
        validate_password(password, email)
    except ValueError as error:
        raise click.ClickException(str(error)) from error

    existing = db.session.execute(
        db.select(User).where(User.email == email)
    ).scalar_one_or_none()
    if existing is not None:
        raise click.ClickException(
            "An account with this email already exists."
        )

    user = User(
        email=email,
        full_name=full_name,
        role=role.lower(),
    )
    user.set_password(password)
    # CLI accounts are created by a trusted operator, so they start verified.
    user.mark_email_verified()
    db.session.add(user)

    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise click.ClickException(
            "An account with this email already exists."
        ) from error
    except SQLAlchemyError as error:
        db.session.rollback()
        raise click.ClickException(
            "User creation failed "
            f"({error.__class__.__name__}). Run 'flask db upgrade' first."
        ) from error

    click.echo(f"Created user id={user.id} role={user.role}.")


@click.command("link-ngo")
@click.option("--email", prompt="NGO account email")
@click.option("--ngo-id", prompt="NGO partner id")
@with_appcontext
def link_ngo_command(email: str, ngo_id: str) -> None:
    """Link an NGO account to its partner record.

    NGO accounts cannot claim an organisation through the public API. An
    administrator runs this command after verifying the organisation.
    """

    try:
        normalized_email = normalize_email(email)
    except ValueError as error:
        raise click.ClickException(str(error)) from error

    user = db.session.execute(
        db.select(User).where(User.email == normalized_email)
    ).scalar_one_or_none()
    if user is None:
        raise click.ClickException("No account exists with that email.")
    if user.role != "ngo":
        raise click.ClickException(
            "The account must have the 'ngo' role before it can be linked."
        )

    ngo = db.session.get(Ngo, ngo_id.strip())
    if ngo is None:
        raise click.ClickException("No NGO partner exists with that id.")

    if ngo.user_id is not None and ngo.user_id != user.id:
        raise click.ClickException(
            "That NGO partner is already linked to another account."
        )
    if user.ngo is not None and user.ngo.id != ngo.id:
        raise click.ClickException(
            "That account is already linked to another NGO partner."
        )

    ngo.user_id = user.id
    try:
        db.session.commit()
    except SQLAlchemyError as error:
        db.session.rollback()
        raise click.ClickException(
            "Linking failed "
            f"({error.__class__.__name__}). Run 'flask db upgrade' first."
        ) from error

    click.echo(f"Linked account {user.email} to NGO {ngo.id} ({ngo.name}).")


@click.command("verify-user")
@click.option("--email", prompt="Account email")
@with_appcontext
def verify_user_command(email: str) -> None:
    """Mark an account email as verified after an operator check."""

    try:
        normalized_email = normalize_email(email)
    except ValueError as error:
        raise click.ClickException(str(error)) from error

    user = db.session.execute(
        db.select(User).where(User.email == normalized_email)
    ).scalar_one_or_none()
    if user is None:
        raise click.ClickException("No account exists with that email.")

    user.mark_email_verified()
    db.session.commit()
    click.echo(f"Email verified for user id={user.id}.")


@click.command("purge-auth-data")
@with_appcontext
def purge_auth_data_command() -> None:
    """Remove expired tokens and idle rate-limit counters."""

    try:
        tokens = purge_expired_tokens()
        throttles = purge_expired_throttles()
    except SQLAlchemyError as error:
        db.session.rollback()
        raise click.ClickException(
            "Cleanup failed "
            f"({error.__class__.__name__}). Run 'flask db upgrade' first."
        ) from error

    click.echo(f"Removed {tokens} expired token rows.")
    click.echo(f"Removed {throttles} idle rate-limit rows.")


def register_cli(app: Flask) -> None:
    """Register FoodBridge commands with the Flask CLI."""

    app.cli.add_command(db_check_command)
    app.cli.add_command(seed_command)
    app.cli.add_command(create_user_command)
    app.cli.add_command(link_ngo_command)
    app.cli.add_command(verify_user_command)
    app.cli.add_command(purge_auth_data_command)
