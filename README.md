# Signal Atlas · Attack Radar

A passive monitoring dashboard for Cloudflare Radar and private sensors. The default demo seeds seven days of synthetic traffic and streams new simulated observations every five seconds. The interface labels the active source.

## Run

From this repository, run:

```sh
docker compose up --build -d
```

Open [the dashboard](http://localhost:3000) or [interactive API documentation](http://localhost:3000/docs). Compose binds to loopback and persists SQLite in the named volume. Use `docker compose down` to stop. Copy `.env.example` to `.env` for customization and rerun Compose after changes.

## Connect Cloudflare Radar

Create a custom API token in the Cloudflare dashboard. Select **Account → Radar → Read**, scope the token to the intended account, and set `CF_API_TOKEN` in the local environment or ignored `.env` file. Only the backend receives this token. [Cloudflare’s token and first-request guide](https://developers.cloudflare.com/radar/get-started/first-request/)

With a token, the default view is network DDoS (L3/4). Select L7 or bot traffic to inspect another dataset. Radar publishes normalized aggregate time series and percentage breakdowns. Combining independently normalized layers would produce a misleading total. The live KPIs show the window, peak normalized activity, leading dimension and number of countries in the displayed rankings. Bot share measures classified bot HTTP traffic, which can include benign bots. The demo and sensor views show event counts.

The adapter uses the following paths relative to `https://api.cloudflare.com/client/v4/radar`.

| Dataset | Paths |
| --- | --- |
| Network DDoS | `attacks/layer3/timeseries`, `summary/{VECTOR,PROTOCOL,INDUSTRY}`, `top/locations/{origin,target}`, `top/attacks` under the same layer |
| HTTP DDoS | `attacks/layer7/timeseries`, `summary/{MITIGATION_PRODUCT,INDUSTRY}`, `top/locations/{origin,target}`, `top/attacks` under the same layer |
| Bot traffic | `http/summary/bot_class`, `http/timeseries_groups/bot_class` |

The map draws routes only when both country codes are available in a pair. Route updates in the Radar feed carry the collection time. Arcs show country-level relationships. Protocols and industries are available in the summary JSON. [Radar attack API](https://developers.cloudflare.com/api/resources/radar/subresources/attacks/) · [Radar HTTP API](https://developers.cloudflare.com/api/resources/radar/subresources/http/)

The scheduler refreshes 1-day and 7-day datasets every 900 seconds by default. Each complete window/layer replaces its cached snapshot transactionally. Fresh snapshots survive restarts. Requests are paced and transient failures back off exponentially. Rate-limit responses honor Retry-After. The last successful data stays available during failures and the UI flags aging snapshots.

## Local sensors

Set a high-entropy `INGEST_API_KEY`. Optionally set `SENSOR_COUNTRY` to the sensor's two-letter destination country. To infer missing origin countries, download MaxMind's GeoLite2 Country binary database under your MaxMind license, put it in `geoip/GeoLite2-Country.mmdb`, and set `GEOLITE2_PATH=/geoip/GeoLite2-Country.mmdb` for Compose. Supplied source countries take precedence. Without either source, the origin stays unknown. [MaxMind GeoLite2](https://dev.maxmind.com/geoip/geolite2-free-geolocation-data/)

With the same key exported in your shell, submit an observation:

```sh
curl --fail-with-body http://localhost:3000/ingest \
  -H "X-API-Key: $INGEST_API_KEY" -H 'Content-Type: application/json' \
  --data "{\"timestamp\":\"$(date -u +%FT%TZ)\",\"src_ip\":\"192.0.2.9\",\"src_country\":\"US\",\"dst_port\":443,\"protocol\":\"TCP\",\"attack_type\":\"WAF block\",\"severity\":\"medium\"}"
```

Select **Local sensors** to see accepted events. Raw IP addresses are discarded during normalization. Timestamps require a time zone. Events expire after seven days. The single ingest credential shares a rolling one-minute quota (120 by default). A rejected rate-limited request returns 429 and Retry-After. CORS origins are comma-separated in `CORS_ORIGINS`. For remote deployment put TLS and any required viewer authentication in front of the service.

## Architecture

```mermaid
flowchart LR
  CF[Cloudflare Radar] --> Poll[Scheduled adapter]
  Poll --> Snap[Normalize aggregate snapshot]
  Demo[Demo adapter] --> Event[Normalized event]
  Sensor[POST /ingest] --> Geo[Validate and resolve GeoIP]
  Geo --> Event
  Snap --> DB[(SQLite)]
  Event --> DB
  DB --> REST[FastAPI summary and rankings]
  DB --> WS[WebSocket notifications after commit]
  REST --> UI[React dashboard]
  WS --> UI
```

- `backend/storage.py` defines the SQLAlchemy tables. Events have a timestamp, source, category, vector, count, geography and optional transport fields. Snapshots are keyed by window and layer and contain a collection timestamp, normalized series, rankings and pairs.
- `backend/normalize.py` defines the sensor input contract and privacy boundary. `backend/adapters/` implements synthetic and official Radar feeds.
- `backend/main.py` owns the scheduler, validation, seven-day retention, REST queries and bounded WebSocket queues. Run one application worker. Multiple workers would require shared fan-out, shared rate limits and a singleton poller.
- `frontend/src/` contains React, the D3 world projection, Recharts activity chart and Tailwind styles. Country geometry is bundled for offline demo use.
- For PostgreSQL, install a compatible SQLAlchemy driver (e.g. psycopg), set `DATABASE_URL` to its connection URL and migrate existing rows separately.

## API

| Method | Path | Result |
| --- | --- | --- |
| GET | `/api/summary` | Source, units, KPIs, time series, rankings, feed and route pairs |
| GET | `/api/timeseries` | UTC epoch-second buckets and values |
| GET | `/api/top/{origins,targets,vectors}` | Ranked names and values |
| POST | `/ingest` | API-key-protected observation, 202 on acceptance |
| WS | `/ws/events` | New sensor/demo events, Radar snapshot notifications and idle heartbeats |

GET routes accept `range=24h|7d` and `kind=all|l3|l7|bot|sensor`. The dashboard refreshes its selected window on stream updates and reconnects after disconnects. Slow consumers can miss older notifications and recover current state through the REST snapshot.

## Add a data adapter

For a push source such as nginx, transform each log record into the documented sensor payload and POST to ingest. For an in-process pull source, add a module to `backend/adapters/`, call it from the lifespan scheduler, validate its input, and pass sanitized event rows to `save` in `backend/main.py`. Add the source to the dashboard query selector and frontend filter. Aggregate providers should return the snapshot shape built by `radar.blank`, preserving units and observed pairs. Commit a complete snapshot before publishing a refresh notification. Include a fixture covering the provider's response shape.

## Development and verification

Use Python 3.11+ and Node.js 22+. From the repository root:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements-dev.txt
python -m pytest -q
(cd frontend && npm ci && npm run build)
uvicorn backend.main:app --port 3000 --no-access-log
```

In another terminal run `.venv/bin/python tests/ws_load.py --clients 32`. Every client connects concurrently and must receive a valid observation or heartbeat within 25 seconds. To use Vite hot reload, run Uvicorn on 8765 and `npm run dev` inside `frontend/`. For native development leave DATABASE_URL unset to use the local radar.db file.
