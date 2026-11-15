"""create application sessions

Revision ID: 0bcbeccf5921
Revises: af5710c5bc20
Create Date: 2026-11-15 18:24:59.307328

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '0bcbeccf5921'
down_revision: Union[str, Sequence[str], None] = 'af5710c5bc20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "app_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cookie_token_hash", postgresql.BYTEA(), nullable=False),
        sa.Column(
            "supabase_session_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("refresh_token_ciphertext", postgresql.BYTEA(), nullable=True),
        sa.Column("refresh_token_nonce", postgresql.BYTEA(), nullable=True),
        sa.Column("encryption_key_version", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("idle_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_reason", sa.Text(), nullable=True),
        sa.Column(
            "refresh_generation",
            sa.BigInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "refresh_lease_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "refresh_lease_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.CheckConstraint(
            "octet_length(cookie_token_hash) = 32",
            name="ck_app_sessions_cookie_token_hash_length",
        ),
        sa.CheckConstraint(
            "refresh_token_nonce IS NULL "
            "OR octet_length(refresh_token_nonce) = 12",
            name="ck_app_sessions_refresh_nonce_length",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'revoked', 'reauth_required')",
            name="ck_app_sessions_status",
        ),
        sa.CheckConstraint(
            "refresh_generation >= 0",
            name="ck_app_sessions_refresh_generation_nonnegative",
        ),
        sa.CheckConstraint(
            "idle_expires_at <= expires_at",
            name="ck_app_sessions_idle_expiry_within_absolute",
        ),
        sa.CheckConstraint(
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
        sa.CheckConstraint(
            "(refresh_lease_id IS NULL) = "
            "(refresh_lease_expires_at IS NULL)",
            name="ck_app_sessions_refresh_lease_all_or_none",
        ),
        sa.CheckConstraint(
            "(status = 'revoked') = (revoked_at IS NOT NULL)",
            name="ck_app_sessions_revoked_at_status",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.user_profiles.id"],
            name="fk_app_sessions_user_id_user_profiles",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_app_sessions"),
        schema="app",
    )
    op.create_index(
        "uq_app_sessions_cookie_token_hash",
        "app_sessions",
        ["cookie_token_hash"],
        unique=True,
        schema="app",
    )
    op.create_index(
        "ix_app_sessions_user_status_expires",
        "app_sessions",
        ["user_id", "status", "expires_at"],
        schema="app",
    )
    op.create_index(
        "ix_app_sessions_status_idle_absolute",
        "app_sessions",
        ["status", "idle_expires_at", "expires_at"],
        schema="app",
    )
    op.create_index(
        "ix_app_sessions_supabase_session_id",
        "app_sessions",
        ["supabase_session_id"],
        schema="app",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_app_sessions_supabase_session_id",
        table_name="app_sessions",
        schema="app",
    )
    op.drop_index(
        "ix_app_sessions_status_idle_absolute",
        table_name="app_sessions",
        schema="app",
    )
    op.drop_index(
        "ix_app_sessions_user_status_expires",
        table_name="app_sessions",
        schema="app",
    )
    op.drop_index(
        "uq_app_sessions_cookie_token_hash",
        table_name="app_sessions",
        schema="app",
    )
    op.drop_table("app_sessions", schema="app")
