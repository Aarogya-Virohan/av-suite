"""Join the Aether and Save-Once migration heads into a single head.

Revision ID: merge20261231_aether_saveonce
Revises: aether20261218, saveonce20261230
Create Date: 2026-12-31

This merge revision joins the two Alembic heads that diverged at elfix20261224:

* aether20261218 (Add Aether runtime controls, accounting and provider leases)
* saveonce20261230 (Keys of finished saves, so that a repeated save is not stored twice)

No schema change: the two branches touch different tables (aether_* vs
save_once_keys). Downgrade never targets this merge directly; roll back by
naming each head individually.
"""

from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = "merge20261231_aether_saveonce"
down_revision: Union[str, Sequence[str], None] = ("aether20261218", "saveonce20261230")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema. No schema change: joins two heads only."""
    pass


def downgrade() -> None:
    """Downgrade schema. No schema change."""
    pass
