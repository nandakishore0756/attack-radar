import asyncio
import hmac
import os
import time
from collections import deque
from contextlib import asynccontextmanager, suppress
from typing import Literal

import anyio
from fastapi import (
    Depends,
    FastAPI,
    APIRouter,
    Request,
    WebSocketDisconnect,
    HTTPException,
    WebSocket,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy import func, select
from starlette.staticfiles import StaticFiles

from . import storage
from .adapters import demo
from .normalize import Sensor, normalize
from .storage import events


def now():
    return int(time.time())


peers = set()
requests = deque()
origins = [
    v.strip()
    for v in os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",")
]


def publish(row):
    for queue in tuple(peers):
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(row)


def save(row):
    with db.begin() as conn:
        key = conn.execute(events.insert().values(**row)).inserted_primary_key[0]
    publish(dict(row, id=key))


async def run():
    from .adapters.radar import poll

    while True:
        with db.begin() as conn:
            conn.execute(events.delete().where(events.c.ts < now() - 7 * 86400))
        if live:
            await poll(db, publish)
            await asyncio.sleep(max(300, int(os.getenv("POLL_SECONDS", "900"))))
        else:
            save(demo.sample(now()))
            await asyncio.sleep(5)


@asynccontextmanager
async def lifespan(app):
    global db, live
    db = storage.connect()
    live = bool(os.getenv("CF_API_TOKEN"))
    requests.clear()
    if not live:
        with db.begin() as conn:
            demo.seed(conn, now())
    task = asyncio.create_task(run())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
    db.dispose()


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-API-Key"],
)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Invalid request fields"}, status_code=422)


def dashboard(
    range: Literal["24h", "7d"] = "24h",
    kind: Literal["all", "l3", "l7", "bot", "sensor"] = "all",
):
    end = now()
    duration = 86400 if range == "24h" else 604800
    step = duration // (24 if range == "24h" else 28)
    source = "sensor" if kind == "sensor" else "radar" if live else "demo"
    if source == "radar":
        from .adapters.radar import view

        return view(db, range, kind)
    conditions = [events.c.ts.between(end - duration, end), events.c.source == source]
    if kind not in ("all", "sensor"):
        conditions.append(events.c.kind == kind)
    volume = func.sum(events.c.volume)
    bucket = (events.c.ts - (end - duration)) // step
    buckets = [0] * (duration // step)
    ranks = {}
    with db.connect() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                select(events)
                .where(*conditions)
                .order_by(events.c.ts.desc(), events.c.id.desc())
                .limit(40)
            ).mappings()
        ]
        for index, value in conn.execute(
            select(bucket, volume).where(*conditions).group_by(bucket)
        ):
            buckets[min(index, len(buckets) - 1)] += value
        for dim in ("origin", "target", "vector"):
            column = events.c[dim]
            ranks[dim] = list(
                conn.execute(
                    select(column, volume)
                    .where(*conditions, column.is_not(None))
                    .group_by(column)
                    .order_by(volume.desc(), column)
                )
            )
        pairs = list(
            conn.execute(
                select(events.c.origin, events.c.target, volume)
                .where(
                    *conditions,
                    events.c.origin.is_not(None),
                    events.c.target.is_not(None),
                )
                .group_by(events.c.origin, events.c.target)
                .order_by(volume.desc())
                .limit(30)
            )
        )

    def top(dim):
        return [dict(name=name, value=value) for name, value in ranks[dim][:10]]

    return dict(
        source=source,
        updated=rows[0]["ts"] if rows else None,
        unit="events",
        total=sum(buckets),
        peak=max(buckets),
        bucketHours=step / 3600,
        origins=top("origin"),
        targets=top("target"),
        vectors=top("vector"),
        countries=len({name for name, _ in ranks["origin"] + ranks["target"]}),
        pairs=[dict(origin=a, target=b, value=v) for a, b, v in pairs],
        feed=rows[:40],
        series=[
            dict(ts=end - duration + i * step, value=v) for i, v in enumerate(buckets)
        ],
    )


@app.get("/api/summary")
def summary(data=Depends(dashboard)):
    return data


@app.get("/api/timeseries")
def series(data=Depends(dashboard)):
    return data["series"]


@app.get("/api/top/{dimension}")
def top(dimension: Literal["origins", "targets", "vectors"], data=Depends(dashboard)):
    return data[dimension]


class IngestRoute(APIRoute):
    """Authenticate before FastAPI reads or parses the request body."""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def authenticate(request: Request):
            key = os.getenv("INGEST_API_KEY")
            provided = request.headers.get("X-API-Key", "")
            if not key or not hmac.compare_digest(key.encode(), provided.encode()):
                raise HTTPException(401, "Invalid key")
            return await handle(request)

        return authenticate


sensor_routes = APIRouter(route_class=IngestRoute)


@sensor_routes.post("/ingest", status_code=202)
async def ingest(item: Sensor):
    stamp = time.monotonic()
    while requests and requests[0] < stamp - 60:
        requests.popleft()
    if len(requests) >= int(os.getenv("INGEST_PER_MINUTE", "120")):
        raise HTTPException(429, "Ingest quota reached", headers={"Retry-After": "60"})
    requests.append(stamp)
    save(normalize(item))
    return {"accepted": True}


app.include_router(sensor_routes)


@app.websocket("/ws/events")
async def stream(ws: WebSocket):
    from urllib.parse import urlsplit

    origin = ws.headers.get("origin")
    if (
        origin
        and origin not in origins
        and urlsplit(origin).netloc != ws.headers.get("host")
    ):
        await ws.close(code=1008)
        return
    await ws.accept()
    queue = asyncio.Queue(64)
    peers.add(queue)

    async def write():
        try:
            while True:
                try:
                    row = await asyncio.wait_for(queue.get(), 15)
                except asyncio.TimeoutError:
                    row = {"source": "heartbeat"}
                await ws.send_json(row)
        except (WebSocketDisconnect, OSError):
            group.cancel_scope.cancel()

    try:
        async with anyio.create_task_group() as group:
            group.start_soon(write)
            while True:
                if (await ws.receive())["type"] == "websocket.disconnect":
                    group.cancel_scope.cancel()
                    break
    finally:
        peers.discard(queue)


if os.path.isdir("frontend/dist"):
    app.mount("/", StaticFiles(directory="frontend/dist", html=True), name="ui")
