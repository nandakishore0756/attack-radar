"""Poll independent aggregate datasets and atomically replace each cached window."""

import asyncio
import os
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx
from sqlalchemy import select

from ..storage import cache

BASE = "https://api.cloudflare.com/client/v4/radar"


def blank(kind):
    return dict(
        source="radar",
        updated=None,
        total=None,
        peak=None,
        countries=0,
        pairs=[],
        feed=[],
        series=[],
        vectors=[],
        origins=[],
        targets=[],
        industries=[],
        protocols=[],
        bucketHours=1,
        unit="Bot share (%)" if kind == "bot" else "Normalized activity",
    )


def ranked(obj):
    return sorted(
        (dict(name=k, value=float(v)) for k, v in obj.items()),
        key=lambda r: -r["value"],
    )


async def collect(client, window, kind):
    data = blank(kind)
    interval = "1h" if window == "24h" else "1d"

    async def get(path, **params):
        await asyncio.sleep(0.25)
        response = await client.get(
            path, params={"dateRange": "1d" if window == "24h" else "7d", **params}
        )
        response.raise_for_status()
        body = response.json()
        if not body.get("success"):
            raise ValueError("Radar request unsuccessful")
        result = body["result"]
        if "meta" in result:
            data.setdefault("metadata", {})[path] = {
                k: result["meta"][k]
                for k in (
                    "dateRange",
                    "lastUpdated",
                    "normalization",
                    "aggInterval",
                    "units",
                )
                if k in result["meta"]
            }
        return result

    if kind == "bot":
        data["botShare"] = float(
            (await get("http/summary/bot_class"))["summary_0"]["bot"]
        )
        series = (await get("http/timeseries_groups/bot_class", aggInterval=interval))[
            "serie_0"
        ]
        values = series["bot"]
    else:
        prefix = "attacks/layer" + ("3" if kind == "l3" else "7") + "/"
        series = (
            await get(
                prefix + "timeseries", aggInterval=interval, normalization="MIN0_MAX"
            )
        )["serie_0"]
        values = series["values"]
        for dim, field in (
            [("vector", "vectors"), ("protocol", "protocols")]
            if kind == "l3"
            else [("mitigation_product", "vectors")]
        ) + [("industry", "industries")]:
            data[field] = ranked(
                (await get(prefix + "summary/" + dim.upper()))["summary_0"]
            )
        for dim in ["origin", "target"]:
            rows = (await get(prefix + "top/locations/" + dim))["top_0"]
            data[dim + "s"] = [
                dict(name=r[dim + "CountryAlpha2"], value=float(r["value"]))
                for r in rows
            ]
        pairs = (await get(prefix + "top/attacks"))["top_0"]
        data["pairs"] = [
            dict(
                origin=r["originCountryAlpha2"],
                target=r["targetCountryAlpha2"],
                value=float(r["value"]),
            )
            for r in pairs
            if r.get("originCountryAlpha2") and r.get("targetCountryAlpha2")
        ]
        data["countries"] = len({r["name"] for r in data["origins"] + data["targets"]})
    data["series"] = [
        dict(
            ts=int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()),
            value=float(v),
        )
        for ts, v in zip(series["timestamps"], values, strict=True)
        if v is not None
    ]
    data["peak"] = max((p["value"] for p in data["series"]), default=None)
    data["bucketHours"] = 1 if interval == "1h" else 24
    stamp = int(time.time())
    data["updated"] = stamp
    data["feed"] = [
        dict(
            id=f"{kind}-{window}-{stamp}-{i}",
            source="radar",
            kind=kind,
            ts=stamp,
            severity="aggregate",
            vector=("L3/4" if kind == "l3" else "L7") + " route update",
            **p,
        )
        for i, p in enumerate(data["pairs"])
    ]
    if not data["feed"]:
        label = {
            "bot": "Bot share updated",
            "l3": "L3/4 activity updated",
            "l7": "L7 activity updated",
        }[kind]
        data["feed"] = [
            dict(
                id=f"{kind}-{window}-{stamp}",
                source="radar",
                kind=kind,
                ts=stamp,
                severity="aggregate",
                vector=label,
            )
        ]
    return data


def view(db, window, kind):
    kind = "l3" if kind == "all" else kind
    with db.connect() as conn:
        row = conn.execute(
            select(cache.c.data).where(cache.c.key == window + kind)
        ).scalar_one_or_none()
    if row is None:
        return dict(
            blank(kind),
            status="Waiting for a successful Radar poll. Check token permissions if this persists.",
        )
    if (
        time.time() - row["updated"]
        > max(300, int(os.getenv("POLL_SECONDS", "900"))) * 2
    ):
        row["status"] = (
            "Showing the last cached Radar snapshot from "
            + datetime.fromtimestamp(row["updated"], timezone.utc).isoformat(
                timespec="minutes"
            )
        )
    return row


def retry_after(response):
    value = response.headers.get("Retry-After", "0")
    try:
        return max(0, float(value))
    except ValueError:
        try:
            return max(0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError):
            return 0


async def poll(db, publish):
    async with httpx.AsyncClient(
        base_url=BASE + "/",
        headers={"Authorization": "Bearer " + os.environ["CF_API_TOKEN"]},
        timeout=20,
    ) as client:
        for window in ("24h", "7d"):
            for kind in ("l3", "l7", "bot"):
                key = window + kind
                with db.connect() as conn:
                    stamp = conn.execute(
                        select(cache.c.ts).where(cache.c.key == key)
                    ).scalar_one_or_none()
                if stamp and time.time() - stamp < max(
                    300, int(os.getenv("POLL_SECONDS", "900"))
                ):
                    continue
                for attempt in range(3):
                    try:
                        data = await collect(client, window, kind)
                    except httpx.HTTPStatusError as exc:
                        code = exc.response.status_code
                        if code in (401, 403):
                            return
                        if code != 429 and code < 500:
                            break
                        await asyncio.sleep(
                            max(2 ** (attempt + 1), retry_after(exc.response))
                        )
                        if code == 429 and attempt == 2:
                            return
                        continue
                    except httpx.RequestError:
                        await asyncio.sleep(2 ** (attempt + 1))
                        continue
                    except (ValueError, TypeError, KeyError):
                        break
                    with db.begin() as conn:
                        conn.execute(cache.delete().where(cache.c.key == key))
                        conn.execute(
                            cache.insert().values(
                                key=key, ts=data["updated"], data=data
                            )
                        )
                    publish(
                        dict(
                            source="radar",
                            kind=kind,
                            window=window,
                            ts=data["updated"],
                            vector="Snapshot updated",
                        )
                    )
                    break
