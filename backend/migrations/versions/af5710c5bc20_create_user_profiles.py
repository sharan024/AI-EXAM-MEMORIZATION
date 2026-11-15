"""create user profiles

Revision ID: af5710c5bc20
Revises:
Create Date: 2026-11-15 18:05:38.574322

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'af5710c5bc20'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS app"))
    op.create_table(
        "user_profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=True),
        sa.Column(
            "preferences",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "jsonb_typeof(preferences) = 'object'",
            name="ck_user_profiles_preferences_object",
        ),
        sa.ForeignKeyConstraint(
            ["id"],
            ["auth.users.id"],
            name="fk_user_profiles_id_auth_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_profiles"),
        schema="app",
    )
    op.execute(
        sa.text(
            """
            CREATE FUNCTION app.set_user_profiles_updated_at()
            RETURNS trigger
            LANGUAGE plpgsql
            SET search_path = pg_catalog
            AS $$
            BEGIN
                NEW.updated_at := pg_catalog.now();
                RETURN NEW;
            END;
            $$
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE TRIGGER user_profiles_set_updated_at
            BEFORE UPDATE ON app.user_profiles
            FOR EACH ROW
            EXECUTE FUNCTION app.set_user_profiles_updated_at()
            """
        )
    )
    op.execute(
        sa.text(
            """
            REVOKE ALL ON FUNCTION app.set_user_profiles_updated_at() FROM PUBLIC
            """
        )
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(
        sa.text(
            "DROP TRIGGER user_profiles_set_updated_at ON app.user_profiles"
        )
    )
    op.execute(
        sa.text("DROP FUNCTION app.set_user_profiles_updated_at()")
    )
    op.drop_table("user_profiles", schema="app")
