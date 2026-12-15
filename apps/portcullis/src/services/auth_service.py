"""Credential checks, login auditing and the bootstrap admin.

Mirrors chat_app/src/services/auth_service.py (same werkzeug hashes, same
bootstrap-admin rules) on portcullis's async database.
"""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from werkzeug.security import check_password_hash, generate_password_hash

from src.db import utcnow
from src.models import Account, AuthSession, LoginAttempt, Permission, Role
from src.services.permissions import ADMIN_ROLE, ALL_PERMISSIONS, is_known_permission, DEFAULT_ROLE_PERMISSIONS

LOGIN_ATTEMPT_RETENTION = timedelta(days=30)

# Password hashing is deliberately slow (scrypt); it runs on a worker thread
# so one login never stalls the event loop for everyone else.


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(generate_password_hash, password)


async def password_matches(password_hash: str, password: str) -> bool:
    return await asyncio.to_thread(check_password_hash, password_hash, password)


_dummy_hash: str | None = None


async def _dummy_password_hash() -> str:
    """A real hash to check against when the username doesn't exist, so an
    unknown user takes as long as a wrong password (no username probing by
    timing)."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = await hash_password(secrets.token_urlsafe(16))
    return _dummy_hash


@dataclass(frozen=True)
class LoginCheck:
    """Outcome of one credential check. `account` is set only on success;
    `account_id` is set whenever the username matched, so a wrong password
    is still attributed to its account in the login audit."""

    account: Account | None
    account_id: int | None


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def verify_credentials(self, username: str, password: str) -> LoginCheck:
        """Unknown user, wrong password and inactive account all come back
        with account=None - callers must not tell these apart to the client."""
        account = await self._session.scalar(select(Account).where(Account.username == username))
        if account is None:
            await password_matches(await _dummy_password_hash(), password)
            return LoginCheck(account=None, account_id=None)
        if not await password_matches(account.password_hash, password) or not account.is_active:
            return LoginCheck(account=None, account_id=account.id)
        return LoginCheck(account=account, account_id=account.id)

    async def account_id_for(self, username: str) -> int | None:
        """Cheap lookup (no hashing) so rate limiting can run before the
        deliberately slow password check."""
        return await self._session.scalar(select(Account.id).where(Account.username == username))

    async def record_login_attempt(self, ip_address: str, account_id: int | None, succeeded: bool) -> None:
        self._session.add(LoginAttempt(ip_address=ip_address, account_id=account_id, succeeded=succeeded))
        await self._session.commit()

    async def purge_login_attempts(self, older_than: timedelta = LOGIN_ATTEMPT_RETENTION) -> int:
        """Drops audit rows nothing reads any more (the rate limiter looks back minutes)."""
        result = await self._session.execute(delete(LoginAttempt).where(LoginAttempt.attempted_at < utcnow() - older_than))
        await self._session.commit()
        return result.rowcount or 0

    async def setup_pending(self) -> bool:
        return await self._session.scalar(select(Account.id).limit(1)) is None

    async def create_first_admin(self, username: str, email: str, password: str) -> bool:
        password_hash = await hash_password(password)
        # Only one request can check and claim an empty database, even across workers.
        await self._session.execute(text("BEGIN IMMEDIATE"))
        if not await self.setup_pending():
            await self._session.rollback()
            return False
        role = await self._session.scalar(select(Role).where(Role.name == ADMIN_ROLE))
        self._session.add(Account(username=username, email=email, password_hash=password_hash,
                                  is_protected=True, email_verified=True, roles=[role]))
        await self._session.commit()
        return True

    async def reset_admin_password(self, password: str) -> str | None:
        admin = (await self._session.scalars(select(Account).where(Account.is_protected.is_(True)))).one_or_none()
        if admin is None:
            return None
        admin.password_hash = await hash_password(password)
        await self._session.execute(delete(AuthSession).where(AuthSession.account_id == admin.id))
        await self._session.execute(delete(LoginAttempt).where(LoginAttempt.account_id == admin.id))
        await self._session.commit()
        return admin.username

    async def ensure_default_role(self, name: str) -> None:
        """Creates the role new registrations get, if missing, with
        DEFAULT_ROLE_PERMISSIONS. An existing role is left exactly as is."""
        if await self._session.scalar(select(Role).where(Role.name == name)) is not None:
            return
        permissions = await self._ensure_permissions()
        self._session.add(
            Role(
                name=name,
                description="Default role for newly registered accounts",
                permissions=[permissions[p] for p in DEFAULT_ROLE_PERMISSIONS],
            )
        )
        await self._session.commit()

    async def _ensure_permissions(self) -> dict[str, Permission]:
        existing = {p.name: p for p in await self._session.scalars(select(Permission))}
        for name, description in ALL_PERMISSIONS.items():
            if name not in existing:
                existing[name] = Permission(name=name, description=description)
                self._session.add(existing[name])
            elif existing[name].description != description:
                existing[name].description = description
        return existing

    async def ensure_admin_role(self) -> None:
        existing = await self._ensure_permissions()

        role = await self._session.scalar(select(Role).where(Role.name == ADMIN_ROLE))
        if role is None:
            role = Role(name=ADMIN_ROLE, description="Full-access bootstrap role")
            self._session.add(role)
        role.permissions = [p for name, p in existing.items() if is_known_permission(name)]
        await self._session.commit()
