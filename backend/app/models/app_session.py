from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import BYTEA, UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AppSession(Base):
    __tablename__ = "app_sessions"
    __table_args__ = (
        CheckConstraint(
            "octet_length(cookie_token_hash) = 32",
            name="ck_app_sessions_cookie_token_hash_length",
        ),
        CheckConstraint(
            "refresh_token_nonce IS NULL "
            "OR octet_length(refresh_token_nonce) = 12",
            name="ck_app_sessions_refresh_nonce_length",
        ),
        CheckConstraint(
            "status IN ('active', 'revoked', 'reauth_required')",
            name="ck_app_sessions_status",
        ),
        CheckConstraint(
            "refresh_generation >= 0",
            name="ck_app_sessions_refresh_generation_nonnegative",
        ),
        CheckConstraint(
            "idle_expires_at <= expires_at",
            name="ck_app_sessions_idle_expiry_within_absolute",
        ),
        CheckConstraint(
            "("
            "refresh_token_ciphertext IS NULL "
            "AND refresh_token_nonce IS NULL "
            "AND encryption_key_version IS NULL"
            ") OR ("
            "refresh_token_ciphertext IS NOT NULL "
            "AND refresh_token_nonce IS NOT NULL "
            "AND encryption_key_version IS NOT NULL"
            ")",
            name="ck_app_sessions_refresh_fields_all_or_none",
        ),
        CheckConstraint(
            "(refresh_lease_id IS NULL) = "
            "(refresh_lease_expires_at IS NULL)",
            name="ck_app_sessions_refresh_lease_all_or_none",
        ),
        CheckConstraint(
            "(status = 'revoked') = (revoked_at IS NOT NULL)",
            name="ck_app_sessions_revoked_at_status",
        ),
        Index(
            "uq_app_sessions_cookie_token_hash",
            "cookie_token_hash",
            unique=True,
        ),
        Index(
            "ix_app_sessions_user_status_expires",
            "user_id",
            "status",
            "expires_at",
        ),
        Index(
            "ix_app_sessions_status_idle_absolute",
            "status",
            "idle_expires_at",
            "expires_at",
        ),
        Index("ix_app_sessions_supabase_session_id", "supabase_session_id"),
        {"schema": "app"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        primary_key=True,
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "app.user_profiles.id",
            name="fk_app_sessions_user_id_user_profiles",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    cookie_token_hash: Mapped[bytes] = mapped_column(BYTEA, nullable=False)
    supabase_session_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        nullable=True,
    )
    refresh_token_ciphertext: Mapped[bytes | None] = mapped_column(
        BYTEA,
        nullable=True,
    )
    refresh_token_nonce: Mapped[bytes | None] = mapped_column(BYTEA, nullable=True)
    encryption_key_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    idle_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    revocation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    refresh_generation: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        server_default=text("0"),
    )
    refresh_lease_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        nullable=True,
    )
    refresh_lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    def __repr__(self) -> str:
        return f"<AppSession status={getattr(self, 'status', None)!r}>"
