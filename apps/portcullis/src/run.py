"""Run Portcullis or reset the protected admin password offline."""
from __future__ import annotations

import argparse
import asyncio
import getpass
import warnings

from src.config import Settings, load_settings


async def reset_password(settings: Settings, password: str) -> str | None:
    from src.db import Database
    from src.services.auth_service import AuthService

    if not settings.database_path.is_file():
        return None
    database = Database(settings.database_url)
    try:
        async with database.sessions() as session:
            return await AuthService(session).reset_admin_password(password)
    finally:
        await database.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", choices=("reset-password",))
    args = parser.parse_args()
    settings = load_settings()
    if args.command == "reset-password":
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                password = getpass.getpass("New admin password: ")
                confirmation = getpass.getpass("Repeat password: ")
            except (getpass.GetPassWarning, EOFError):
                parser.exit(1, "Run reset-password in an interactive terminal.\n")
        if len(password) not in range(8, 1025) or password != confirmation:
            parser.exit(1, "Passwords must match and be 8–1024 characters.\n")
        username = asyncio.run(reset_password(settings, password))
        if username is None:
            parser.exit(1, "No protected administrator found. No password was changed.\n")
        print(f"Password reset for {username}. Its sessions were revoked.")
        return

    import uvicorn
    from src.app import create_app

    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
