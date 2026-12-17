import os

from sqlalchemy import JSON, Column, Integer, MetaData, String, Table, create_engine
from sqlalchemy.pool import StaticPool

metadata = MetaData()
events = Table(
    "events",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("source", String, index=True),
    Column("ts", Integer, index=True),
    Column("origin", String),
    Column("target", String),
    Column("kind", String),
    Column("vector", String),
    Column("severity", String),
    Column("volume", Integer),
    Column("port", Integer),
    Column("protocol", String),
)
cache = Table(
    "snapshots",
    metadata,
    Column("key", String, primary_key=True),
    Column("ts", Integer),
    Column("data", JSON),
)


def connect():
    url = os.getenv("DATABASE_URL", "sqlite:///radar.db")
    args = (
        {"connect_args": {"check_same_thread": False}}
        if url.startswith("sqlite")
        else {}
    )
    if url.endswith(":memory:"):
        args["poolclass"] = StaticPool
    engine = create_engine(url, **args)
    metadata.create_all(engine)
    return engine
