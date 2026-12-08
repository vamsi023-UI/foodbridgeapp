"""link domain records to user accounts

Revision ID: b7e4c1a9d2f0
Revises: ac4223d534ac
Create Date: 2026-12-05 12:30:00.000000

"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "b7e4c1a9d2f0"
down_revision = "ac4223d534ac"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("donations", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("created_by_id", sa.Integer(), nullable=True)
        )
        batch_op.create_index(
            "ix_donations_created_by_id", ["created_by_id"], unique=False
        )
        batch_op.create_foreign_key(
            "fk_donations_created_by_id_users",
            "users",
            ["created_by_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("ngos", schema=None) as batch_op:
        batch_op.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        batch_op.create_unique_constraint("uq_ngos_user_id", ["user_id"])
        batch_op.create_foreign_key(
            "fk_ngos_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("volunteers", schema=None) as batch_op:
        batch_op.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        batch_op.create_unique_constraint("uq_volunteers_user_id", ["user_id"])
        batch_op.create_foreign_key(
            "fk_volunteers_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade():
    with op.batch_alter_table("volunteers", schema=None) as batch_op:
        batch_op.drop_constraint(
            "fk_volunteers_user_id_users", type_="foreignkey"
        )
        batch_op.drop_constraint("uq_volunteers_user_id", type_="unique")
        batch_op.drop_column("user_id")

    with op.batch_alter_table("ngos", schema=None) as batch_op:
        batch_op.drop_constraint("fk_ngos_user_id_users", type_="foreignkey")
        batch_op.drop_constraint("uq_ngos_user_id", type_="unique")
        batch_op.drop_column("user_id")

    with op.batch_alter_table("donations", schema=None) as batch_op:
        batch_op.drop_constraint(
            "fk_donations_created_by_id_users", type_="foreignkey"
        )
        batch_op.drop_index("ix_donations_created_by_id")
        batch_op.drop_column("created_by_id")
