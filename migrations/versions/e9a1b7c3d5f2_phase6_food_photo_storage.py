"""phase 6 food photo storage

Revision ID: e9a1b7c3d5f2
Revises: c4e8b1f6a2d9
Create Date: 2026-12-06 16:00:00.000000

"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "e9a1b7c3d5f2"
down_revision = "c4e8b1f6a2d9"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("donations", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("image_key", sa.String(length=191), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "image_content_type", sa.String(length=32), nullable=True
            )
        )
        batch_op.add_column(
            sa.Column("image_size", sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("image_updated_at", sa.DateTime(), nullable=True)
        )
        batch_op.create_unique_constraint(
            "uq_donations_image_key", ["image_key"]
        )
        batch_op.create_check_constraint(
            "ck_donations_image_size_nonnegative",
            "image_size IS NULL OR image_size >= 0",
        )


def downgrade():
    with op.batch_alter_table("donations", schema=None) as batch_op:
        batch_op.drop_constraint(
            "ck_donations_image_size_nonnegative", type_="check"
        )
        batch_op.drop_constraint(
            "uq_donations_image_key", type_="unique"
        )
        batch_op.drop_column("image_updated_at")
        batch_op.drop_column("image_size")
        batch_op.drop_column("image_content_type")
        batch_op.drop_column("image_key")
