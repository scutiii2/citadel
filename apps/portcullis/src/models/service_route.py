from __future__ import annotations

from datetime import datetime

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from src.db import Base, utcnow


class ServiceRoute(Base):
    """A web UI on the host that logged-in accounts open through `/api/svc/<slug>/`.
    `permission` is a permission name the account must hold; empty means any verified account."""

    __tablename__ = "service_routes"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(200))
    permission: Mapped[str] = mapped_column(String(60), default="")
    enabled: Mapped[bool] = mapped_column(default=True)
    # Point the page's root-relative src/href/action/poster at this route's prefix (see routes/service_routes.py).
    rewrite_paths: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
