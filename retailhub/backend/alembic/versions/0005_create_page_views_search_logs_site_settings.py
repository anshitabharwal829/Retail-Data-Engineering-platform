"""create page_views, search_logs and site_settings

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('page_views',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('session_id', sa.String(length=64), nullable=False),
    sa.Column('page_type', sa.Enum('home', 'category', 'product', 'cart', 'checkout', 'search', 'other', name='pagetype'), nullable=False),
    sa.Column('page_identifier', sa.String(length=280), nullable=True),
    sa.Column('referrer_url', sa.String(length=500), nullable=True),
    sa.Column('utm_source', sa.String(length=100), nullable=True),
    sa.Column('utm_medium', sa.String(length=100), nullable=True),
    sa.Column('utm_campaign', sa.String(length=100), nullable=True),
    sa.Column('device_type', sa.Enum('desktop', 'mobile', 'tablet', name='devicetype'), nullable=False),
    sa.Column('browser', sa.String(length=50), nullable=True),
    sa.Column('duration_seconds', sa.Integer(), nullable=True),
    sa.Column('created_at', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
    sa.Column('updated_at', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_page_views_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_page_views'))
    )
    op.create_index('ix_page_views_created_at', 'page_views', ['created_at'], unique=False)
    op.create_index('ix_page_views_session_created', 'page_views', ['session_id', 'created_at'], unique=False)
    op.create_index('ix_page_views_type_identifier', 'page_views', ['page_type', 'page_identifier'], unique=False)
    op.create_index(op.f('ix_page_views_updated_at'), 'page_views', ['updated_at'], unique=False)
    op.create_index(op.f('ix_page_views_user_id'), 'page_views', ['user_id'], unique=False)
    op.create_table('site_settings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('key', sa.String(length=100), nullable=False),
    sa.Column('value', sa.Text(), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('updated_by', sa.Integer(), nullable=True),
    sa.Column('created_at', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
    sa.Column('updated_at', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)'), nullable=False),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], name=op.f('fk_site_settings_updated_by_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_site_settings')),
    sa.UniqueConstraint('key', name=op.f('uq_site_settings_key'))
    )
    op.create_index(op.f('ix_site_settings_updated_at'), 'site_settings', ['updated_at'], unique=False)
    settings_table = sa.table('site_settings', sa.column('key', sa.String), sa.column('value', sa.Text), sa.column('description', sa.String))
    op.bulk_insert(settings_table, [
        {'key': 'cart_abandon_minutes', 'value': '30',
         'description': 'An active cart with items that nobody has touched for this many minutes is marked abandoned.'},
    ])
    op.create_table('search_logs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('session_id', sa.String(length=64), nullable=False),
    sa.Column('query_text', sa.String(length=200), nullable=False),
    sa.Column('filters_applied', sa.JSON(), nullable=True),
    sa.Column('results_count', sa.Integer(), nullable=False),
    sa.Column('clicked_product_id', sa.Integer(), nullable=True),
    sa.Column('created_at', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
    sa.Column('updated_at', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)'), nullable=False),
    sa.ForeignKeyConstraint(['clicked_product_id'], ['products.id'], name=op.f('fk_search_logs_clicked_product_id_products')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_search_logs_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_search_logs'))
    )
    op.create_index(op.f('ix_search_logs_clicked_product_id'), 'search_logs', ['clicked_product_id'], unique=False)
    op.create_index('ix_search_logs_created_at', 'search_logs', ['created_at'], unique=False)
    op.create_index('ix_search_logs_session_created', 'search_logs', ['session_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_search_logs_updated_at'), 'search_logs', ['updated_at'], unique=False)
    op.create_index(op.f('ix_search_logs_user_id'), 'search_logs', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_search_logs_user_id'), table_name='search_logs')
    op.drop_index(op.f('ix_search_logs_updated_at'), table_name='search_logs')
    op.drop_index('ix_search_logs_session_created', table_name='search_logs')
    op.drop_index('ix_search_logs_created_at', table_name='search_logs')
    op.drop_index(op.f('ix_search_logs_clicked_product_id'), table_name='search_logs')
    op.drop_table('search_logs')
    op.drop_index(op.f('ix_site_settings_updated_at'), table_name='site_settings')
    op.drop_table('site_settings')
    op.drop_index(op.f('ix_page_views_user_id'), table_name='page_views')
    op.drop_index(op.f('ix_page_views_updated_at'), table_name='page_views')
    op.drop_index('ix_page_views_type_identifier', table_name='page_views')
    op.drop_index('ix_page_views_session_created', table_name='page_views')
    op.drop_index('ix_page_views_created_at', table_name='page_views')
    op.drop_table('page_views')
