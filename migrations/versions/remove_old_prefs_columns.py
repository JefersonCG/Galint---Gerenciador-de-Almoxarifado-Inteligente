"""revisão vazia (antigas preferências de aviso)

Revision ID: remove_old_prefs_cols
Revises: notif_prefs_001
Create Date: 2026-01-30 12:35:00.000000

Revisão esvaziada em 21/12/2026: o que ela mexia saiu do sistema (ver docs/historico). O número fica para não
quebrar a cadeia de revisões.
"""


# revision identifiers, used by Alembic.
revision = 'remove_old_prefs_cols'
down_revision = 'notif_prefs_001'
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
