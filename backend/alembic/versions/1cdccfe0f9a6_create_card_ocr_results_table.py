"""create_card_ocr_results_table

Revision ID: 1cdccfe0f9a6
Revises: 107f7291b232
Create Date: 2026-11-27 13:19:16.932956

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '1cdccfe0f9a6'
down_revision: Union[str, Sequence[str], None] = '107f7291b232'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'card_ocr_results',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('object_id', sa.UUID(), nullable=False),
        sa.Column('post_id', sa.UUID(), nullable=False),
        sa.Column('card_type', sa.String(length=32), server_default='other_card', nullable=False),
        sa.Column('holder_name', sa.String(length=128), nullable=True),
        sa.Column('holder_name_norm', sa.String(length=128), nullable=True),
        sa.Column('card_number_masked', sa.String(length=64), nullable=True),
        sa.Column('card_number_last4', sa.String(length=16), nullable=True),
        sa.Column('card_number_hash', sa.String(length=64), nullable=True),
        sa.Column('issuer_org', sa.String(length=128), nullable=True),
        sa.Column('issuer_org_norm', sa.String(length=128), nullable=True),
        sa.Column('birth_or_expiry', sa.String(length=32), nullable=True),
        sa.Column('raw_ocr_text', sa.Text(), nullable=True),
        sa.Column('ocr_confidence', sa.Float(), server_default='0.0', nullable=True),
        sa.Column('extracted_metadata', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['object_id'], ['detected_objects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['post_id'], ['posts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('object_id', name='uq_card_ocr_results_object_id'),
    )
    op.create_index(op.f('ix_card_ocr_results_card_number_hash'), 'card_ocr_results', ['card_number_hash'], unique=False)
    op.create_index(op.f('ix_card_ocr_results_card_number_last4'), 'card_ocr_results', ['card_number_last4'], unique=False)
    op.create_index(op.f('ix_card_ocr_results_card_type'), 'card_ocr_results', ['card_type'], unique=False)
    op.create_index(op.f('ix_card_ocr_results_holder_name_norm'), 'card_ocr_results', ['holder_name_norm'], unique=False)
    op.create_index(op.f('ix_card_ocr_results_issuer_org_norm'), 'card_ocr_results', ['issuer_org_norm'], unique=False)
    op.create_index(op.f('ix_card_ocr_results_post_id'), 'card_ocr_results', ['post_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_card_ocr_results_post_id'), table_name='card_ocr_results')
    op.drop_index(op.f('ix_card_ocr_results_issuer_org_norm'), table_name='card_ocr_results')
    op.drop_index(op.f('ix_card_ocr_results_holder_name_norm'), table_name='card_ocr_results')
    op.drop_index(op.f('ix_card_ocr_results_card_type'), table_name='card_ocr_results')
    op.drop_index(op.f('ix_card_ocr_results_card_number_last4'), table_name='card_ocr_results')
    op.drop_index(op.f('ix_card_ocr_results_card_number_hash'), table_name='card_ocr_results')
    op.drop_table('card_ocr_results')
