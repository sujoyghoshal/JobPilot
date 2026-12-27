"""recruiter discovery metadata, per-job pipeline state, attachment filename

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('job') as b:
        b.add_column(sa.Column('pipeline_state', sa.JSON(), nullable=True))
    with op.batch_alter_table('hr_contact') as b:
        b.add_column(sa.Column('provider', sa.String(length=50), nullable=True))
        b.add_column(sa.Column('company_domain', sa.String(length=255), nullable=True))
        b.add_column(sa.Column('confidence', sa.Integer(), nullable=True))
        b.add_column(sa.Column('verification_detail', sa.String(length=200), nullable=True))
        b.add_column(sa.Column('verified_at', sa.DateTime(), nullable=True))
    with op.batch_alter_table('email_message') as b:
        b.add_column(sa.Column('attachment_filename', sa.String(length=300), nullable=True))
    # MX + domain match alone does not prove a mailbox exists: old "verified" contacts become "domain_match".
    op.execute("UPDATE hr_contact SET verification_status='domain_match' WHERE verification_status='verified' AND provider IS NULL")


def downgrade():
    with op.batch_alter_table('email_message') as b:
        b.drop_column('attachment_filename')
    with op.batch_alter_table('hr_contact') as b:
        for c in ('verified_at', 'verification_detail', 'confidence', 'company_domain', 'provider'):
            b.drop_column(c)
    with op.batch_alter_table('job') as b:
        b.drop_column('pipeline_state')
