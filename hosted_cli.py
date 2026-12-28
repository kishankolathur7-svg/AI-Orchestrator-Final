"""
AI Orchestrator - Hosted Application CLI.

Supports:
- PostgreSQL / Neon connectivity verification
- Secure TLS configuration
- Administrator account creation
- Existing account promotion
- Regular user creation
- Session revocation
- Hosted application startup
"""

import argparse
import getpass
import os
import pathlib
import sys
import urllib.parse

import certifi

from nexus.providers import read_env
from nexus.accounts import Accounts, user_name
from server import Config, create_app


def load(path=".env.production"):
    """Load hosted configuration privately."""

    file = pathlib.Path(path)

    if not file.is_file():
        raise ValueError(
            "Create .env.production from "
            ".env.production.example first."
        )

    values = read_env(file)

    config_keys = (
        "DATABASE_URL",
        "NEXUS_ENCRYPTION_KEY",
        "NEXUS_PUBLIC_ORIGIN",
        "NEXUS_DEV_MODE",
        "NEXUS_DATA_DIR",
        "PORT",
    )

    for key in config_keys:
        if key in values:
            os.environ[key] = values[key]

    database_url = os.environ.get("DATABASE_URL", "").strip()

    if database_url:
        parsed = urllib.parse.urlsplit(database_url)

        params = dict(
            urllib.parse.parse_qsl(
                parsed.query,
                keep_blank_values=True
            )
        )

        # Use the installed CA bundle for Neon PostgreSQL.
        # This avoids incompatible Linux certificate paths
        # when running the application on Windows.
        if (
            parsed.hostname
            and parsed.hostname.lower().endswith(".neon.tech")
        ):
            params["sslmode"] = "verify-full"
            params["sslrootcert"] = certifi.where()

            database_url = urllib.parse.urlunsplit(
                (
                    parsed.scheme,
                    parsed.netloc,
                    parsed.path,
                    urllib.parse.urlencode(params),
                    parsed.fragment,
                )
            )

            os.environ["DATABASE_URL"] = database_url

    return Config.from_env()


def check_database(cfg):
    """Verify the configured PostgreSQL connection and TLS."""

    if not cfg.url:
        print(
            "Local SQLite development mode. "
            "No PostgreSQL database configured."
        )
        return

    import psycopg

    print("Checking PostgreSQL connection...")

    with psycopg.connect(
        cfg.url,
        connect_timeout=20
    ) as connection:

        if not connection.pgconn.ssl_in_use:
            raise ValueError(
                "Database connection is not secured with TLS."
            )

        database_name = connection.execute(
            "SELECT current_database()"
        ).fetchone()[0]

        connection.execute("SELECT 1").fetchone()

        print("----------------------------------------")
        print("PostgreSQL connection: SUCCESS")
        print("TLS encryption: ENABLED")
        print("Database:", database_name)
        print("----------------------------------------")


def start_application(cfg):
    """Start the hosted AI Orchestrator application."""

    import uvicorn

    host = "127.0.0.1" if cfg.dev else "0.0.0.0"

    port = int(
        os.environ.get("PORT", "8000")
    )

    print("----------------------------------------")
    print("Starting AI Orchestrator")
    print("----------------------------------------")
    print("Application:", cfg.origin)
    print("Admin dashboard:", cfg.origin + "/admin")
    print(
        "Database:",
        "PostgreSQL" if cfg.url else "SQLite"
    )
    print("----------------------------------------")

    uvicorn.run(
        create_app(cfg),
        host=host,
        port=port,
        workers=1,
        proxy_headers=False,
        limit_concurrency=80,
    )


def create_account(accounts, username, administrator=False):
    """Create an administrator or regular user account."""

    password = getpass.getpass(
        "Password (minimum 12 characters): "
    )

    if len(password) < 12:
        raise ValueError(
            "Password must contain at least 12 characters."
        )

    confirm = getpass.getpass("Confirm password: ")

    if password != confirm:
        raise ValueError("Passwords do not match.")

    accounts.create(
        username,
        password,
        admin=administrator
    )

    if administrator:
        print("Administrator account created successfully.")
    else:
        print("Regular user account created successfully.")


def main():
    parser = argparse.ArgumentParser(
        description="AI Orchestrator Hosted Application CLI"
    )

    parser.add_argument(
        "action",
        choices=[
            "check",
            "serve",
            "create",
            "create-admin",
            "promote",
            "revoke",
        ],
    )

    parser.add_argument(
        "username",
        nargs="?"
    )

    parser.add_argument(
        "--env-file",
        default=".env.production"
    )

    args = parser.parse_args()

    try:
        cfg = load(args.env_file)

        # Database verification
        if args.action == "check":
            check_database(cfg)
            return

        # Start hosted application
        if args.action == "serve":
            start_application(cfg)
            return

        # Account operations
        if not args.username:
            raise ValueError(
                "Please supply an account username."
            )

        username = user_name(args.username)

        accounts = Accounts(
            cfg.root,
            cfg.url,
            cfg.key
        )

        if args.action == "promote":
            accounts.promote(username)

            print(
                f"Administrator enabled for {username}."
            )
            print("Please sign in again.")

        elif args.action == "revoke":
            accounts.revoke(username)
            print("Account sessions revoked successfully.")

        elif args.action == "create-admin":
            create_account(
                accounts,
                username,
                administrator=True
            )

        elif args.action == "create":
            create_account(
                accounts,
                username,
                administrator=False
            )

    except ValueError as error:
        print(
            "Configuration or account error:",
            str(error),
            file=sys.stderr
        )

        raise SystemExit(1)

    except Exception as error:
        # Do not print raw database configuration or secrets.
        print(
            "Operation failed:",
            type(error).__name__,
            file=sys.stderr
        )

        print(
            "Check the database configuration, "
            "credentials, connectivity and permissions.",
            file=sys.stderr
        )

        raise SystemExit(1)


if __name__ == "__main__":
    main()