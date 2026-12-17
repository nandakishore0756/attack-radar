import random
from math import sin

from sqlalchemy import select

from ..storage import events

routes = [
    ("CN", "US"),
    ("RU", "DE"),
    ("US", "GB"),
    ("BR", "US"),
    ("IN", "SG"),
    ("CN", "JP"),
    ("DE", "IN"),
    ("RU", "US"),
    ("BR", "ZA"),
    ("US", "AU"),
    ("IN", "FR"),
]
vectors = [
    ("l3", "UDP flood"),
    ("l3", "SYN flood"),
    ("l7", "HTTP flood"),
    ("bot", "Bot traffic"),
    ("l3", "ICMP flood"),
]


def sample(ts, rng=random):
    origin, target = rng.choice(routes)
    kind, vector = rng.choices(vectors, weights=[37, 22, 22, 13, 6])[0]
    return dict(
        ts=ts,
        source="demo",
        origin=origin,
        target=target,
        kind=kind,
        vector=vector,
        severity=rng.choice(["high", "medium", "critical", "low"]),
        volume=rng.randint(60, 220),
        port=None,
        protocol=None,
    )


def seed(conn, now):
    if conn.execute(
        select(events.c.id).where(events.c.source == "demo").limit(1)
    ).first():
        return
    rng = random.Random(82)
    rows = []
    for minute in range(0, 7 * 1440, 3):
        ts = now - minute * 60
        row = sample(ts, rng)
        row["volume"] = int(row["volume"] * (1.8 + sin(minute / 90) + rng.random()))
        rows.append(row)
    conn.execute(events.insert(), rows)
