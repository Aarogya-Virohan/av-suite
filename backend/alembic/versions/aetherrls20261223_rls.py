"""Enable forced tenant row security for existing Aether tables.

Revision ID: aetherrls20261223
Revises: aether20261218
"""

from typing import Sequence, Union

from alembic import op

revision: str = "aetherrls20261223"
down_revision: Union[str, Sequence[str], None] = "aether20261218"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Runtime control and global provider leases contain no clinic content; the
    # application still gates access through authenticated platform/clinic code.
    op.execute("ALTER TABLE aether_runtime_control ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE aether_runtime_control FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY aether_runtime_control_singleton ON aether_runtime_control "
        "USING (id = 1) WITH CHECK (id = 1)"
    )
    op.execute("ALTER TABLE aether_provider_leases ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE aether_provider_leases FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY aether_provider_leases_runtime ON aether_provider_leases "
        "USING (true) WITH CHECK (true)"
    )

    tenant_policy = (
        "(clinic_id = NULLIF(current_setting('app.aether_clinic_id', true), '')::uuid "
        "AND user_id = NULLIF(current_setting('app.aether_user_id', true), '')::uuid) "
        "OR current_setting('app.aether_maintenance', true) = 'true'"
    )
    for table in ("aether_token_reservations", "aether_conversations"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant_scope ON {table} "
            f"USING ({tenant_policy}) WITH CHECK ({tenant_policy})"
        )


def downgrade() -> None:
    for table in (
        "aether_conversations",
        "aether_token_reservations",
        "aether_provider_leases",
        "aether_runtime_control",
    ):
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_scope ON {table}")
        if table == "aether_provider_leases":
            op.execute(
                "DROP POLICY IF EXISTS aether_provider_leases_runtime ON aether_provider_leases"
            )
        if table == "aether_runtime_control":
            op.execute(
                "DROP POLICY IF EXISTS aether_runtime_control_singleton ON aether_runtime_control"
            )
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
