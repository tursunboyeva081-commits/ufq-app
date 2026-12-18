from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

import config

pool: ConnectionPool | None = None

# Faqat qo'shuvchi sxema: hech narsa o'chirilmaydi (DROP yo'q).
SCHEMA = """
create table if not exists users (
    tg_id bigint primary key,
    phone text not null,
    region text not null,
    first_name text not null default '',
    lang text not null default 'uz',
    theme text not null default 'light',
    created_at timestamptz not null default now()
);
create table if not exists listings (
    id bigserial primary key,
    seller_id bigint not null references users(tg_id),
    title text not null,
    description text not null default '',
    start_price bigint not null,
    est_price bigint,
    current_price bigint not null,
    bids_count int not null default 0,
    duration_hours int not null,
    region text not null,
    photos jsonb not null default '[]',
    video text,
    phone text not null,
    status text not null default 'pending',
    winner_id bigint,
    created_at timestamptz not null default now(),
    approved_at timestamptz,
    ends_at timestamptz
);
create index if not exists listings_status_ends on listings (status, ends_at);
create index if not exists listings_seller on listings (seller_id);
create table if not exists bids (
    id bigserial primary key,
    listing_id bigint not null references listings(id),
    bidder_id bigint not null references users(tg_id),
    amount bigint not null,
    created_at timestamptz not null default now()
);
create table if not exists media (
    id uuid primary key default gen_random_uuid(),
    owner bigint not null references users(tg_id),
    data bytea not null,
    created_at timestamptz not null default now()
);
create index if not exists media_owner on media (owner, created_at);
create index if not exists bids_listing on bids (listing_id, amount desc);
"""


def init_pool() -> None:
    global pool
    pool = ConnectionPool(
        config.DATABASE_URL,
        min_size=1,
        max_size=5,
        kwargs={"row_factory": dict_row},
        check=ConnectionPool.check_connection,
        open=True,
    )
    with pool.connection() as c:
        c.execute(SCHEMA)


def close_pool() -> None:
    if pool:
        pool.close()


def conn():
    assert pool is not None, "baza ulanmagan"
    return pool.connection()
