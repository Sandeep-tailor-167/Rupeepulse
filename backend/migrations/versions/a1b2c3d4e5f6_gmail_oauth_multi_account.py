"""gmail oauth multi-account + processed_emails

- oauth_connections unique key moves from (user_id, provider) to
  (provider, provider_sub) so one user can connect multiple Gmail accounts.
- new processed_emails table tracks pipeline outcomes per message.

Revision ID: a1b2c3d4e5f6
Revises: 158c95e71975
Create Date: 2026-12-23
"""
from alembic import op
import sqlalchemy as sa


revision = 'a1b2c3d4e5f6'
down_revision = '158c95e71975'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('oauth_connections') as batch:
        batch.drop_constraint('uq_oauth_user_provider', type_='unique')
        batch.create_unique_constraint('uq_oauth_provider_sub', ['provider', 'provider_sub'])

    op.create_table('processed_emails',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('gmail_account_id', sa.Integer(), nullable=False),
        sa.Column('message_id', sa.String(length=64), nullable=False),
        sa.Column('outcome', sa.String(length=20), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['gmail_account_id'], ['gmail_accounts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('gmail_account_id', 'message_id', name='uq_processed_gmail_msg')
    )
    op.create_index(op.f('ix_processed_emails_gmail_account_id'), 'processed_emails', ['gmail_account_id'])


def downgrade() -> None:
    op.drop_index(op.f('ix_processed_emails_gmail_account_id'), table_name='processed_emails')
    op.drop_table('processed_emails')
    with op.batch_alter_table('oauth_connections') as batch:
        batch.drop_constraint('uq_oauth_provider_sub', type_='unique')
        batch.create_unique_constraint('uq_oauth_user_provider', ['user_id', 'provider'])
