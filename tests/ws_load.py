"""Concurrent passive readers. Each must see a server message before the deadline."""

import argparse
import asyncio
import json

from websockets.asyncio.client import connect


async def reader(url):
    async with connect(url, open_timeout=15) as ws:
        row = json.loads(await asyncio.wait_for(ws.recv(), 25))
        assert "source" in row


async def run(args):
    await asyncio.gather(*(reader(args.url) for _ in range(args.clients)))
    print(f"{args.clients} concurrent readers received a message")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="ws://localhost:3000/ws/events")
    p.add_argument("--clients", type=int, default=32)
    asyncio.run(run(p.parse_args()))
