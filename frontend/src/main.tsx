import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  AudioLines,
  ChartNoAxesCombined,
  ChevronDown,
  Clock3,
  Database,
  Globe2,
  Layers3,
  ListFilter,
  Pause,
  Play,
  RadioTower,
  Shield,
  Target,
  Terminal,
  Zap,
} from "lucide-react";
import {
  AreaChart,
  Area,
  ResponsiveContainer,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import { World } from "./Map";
import { Data, Entry, Rank, country, time, colors } from "./types";
import "./style.css";
const empty: Data = {
  source: "connecting",
  updated: null,
  unit: "events",
  total: null,
  peak: null,
  bucketHours: 1,
  countries: 0,
  origins: [],
  targets: [],
  vectors: [],
  pairs: [],
  feed: [],
  series: [],
};
const fmt = (n: number | null) =>
  n == null ? "—" : n.toLocaleString("en-US", { maximumFractionDigits: 2 });
function App() {
  const [range, R] = useState("24h"),
    [kind, K] = useState("all"),
    [d, D] = useState(empty),
    [live, L] = useState(false),
    [pause, P] = useState(false),
    [error, E] = useState(false),
    [tab, T] = useState("Overview"),
    [clock, C] = useState(Date.now());
  const [frozen, F] = useState<Entry[]>([]);
  const [radarMode, setRadarMode] = useState(false);
  useEffect(() => {
    const id = setInterval(() => C(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  useEffect(() => {
    let stop = false,
      ws: WebSocket,
      retry: number,
      pending = false;
    const ac = new AbortController();
    async function refresh() {
      if (pending) return;
      pending = true;
      try {
        const res = await fetch(
          "/api/summary?" + new URLSearchParams({ range, kind }),
          { signal: ac.signal },
        );
        if (!res.ok) throw Error();
        let data = await res.json();
        if (!stop) {
          D(data);
          if (data.source === "radar") setRadarMode(true);
          if (data.source === "demo") setRadarMode(false);
          E(false);
        }
      } catch {
        if (!stop) E(true);
      } finally {
        pending = false;
      }
    }
    function open() {
      ws = new WebSocket(
        (location.protocol === "https:" ? "wss://" : "ws://") +
          location.host +
          "/ws/events",
      );
      ws.onopen = () => {
        L(true);
        refresh();
      };
      ws.onmessage = (e) => {
        if (JSON.parse(e.data).source !== "heartbeat") refresh();
      };
      ws.onclose = () => {
        if (!stop) {
          L(false);
          retry = window.setTimeout(open, 2500);
        }
      };
    }
    D(empty);
    P(false);
    refresh();
    open();
    const timer = setInterval(refresh, 15000);
    return () => {
      stop = true;
      ac.abort();
      clearInterval(timer);
      clearTimeout(retry);
      ws.close();
    };
  }, [range, kind]);
  const entries = pause ? frozen : d.feed;
  const vector = d.vectors[0],
    radar = d.source === "radar";
  function jump(name: string, id: string) {
    T(name);
    document
      .getElementById(id)
      ?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  const kpis = [
    {
      label:
        radar && kind === "bot"
          ? "Bot share"
          : radar
            ? "Data window"
            : "Total attacks",
      value:
        radar && kind === "bot"
          ? fmt(d.botShare ?? null) + "%"
          : radar
            ? range
            : fmt(d.total),
      detail:
        radar && kind === "bot"
          ? "Share of HTTP requests"
          : radar
            ? "Radar aggregate window"
            : "Events in selected period",
      icon: Shield,
      color: 0,
    },
    {
      label: "Peak activity",
      value: fmt(d.peak),
      detail: radar
        ? d.unit
        : `Events per ${d.bucketHours === 1 ? "hour" : d.bucketHours + " hours"}`,
      icon: Activity,
      color: 1,
    },
    {
      label:
        "Top " + (radar && kind === "l7" ? "mitigation product" : "vector"),
      value: vector?.name || "—",
      detail: vector
        ? (radar
            ? fmt(vector.value)
            : fmt((100 * vector.value) / (d.total || 1))) + "% of activity"
        : "Awaiting observations",
      icon: Zap,
      color: 2,
    },
    {
      label: "Countries observed",
      value: fmt(d.countries),
      detail: radar ? "In displayed rankings" : "Origins and targets",
      icon: Globe2,
      color: 3,
    },
  ];
  return (
    <>
      <header>
        <div className="brand">
          <span className="brandIcon">
            <RadioTower size={22} />
          </span>
          Signal<span>Atlas</span>
        </div>
        <i className="navsep" />
        <nav>
          {[
            ["Overview", "overview"],
            ["Analytics", "analytics"],
            ["Event feed", "feed"],
          ].map(([n, id]) => (
            <button
              className={tab === n ? "active" : ""}
              key={n}
              onClick={() => jump(n, id)}
            >
              {n}
            </button>
          ))}
        </nav>
        <div className="system">
          <i className={live ? "led" : "led amber"} />
          {live ? "Stream online" : "Connecting"}
        </div>
      </header>
      <main id="overview">
        <section className="intro">
          <div>
            <small className="eyebrow">
              <i /> NETWORK INTELLIGENCE
            </small>
            <h1>Attack overview</h1>
            <p>Global attack activity and network telemetry in real time.</p>
          </div>
          <div className="filters">
            <label>
              <ListFilter size={14} />
              <select
                aria-label="Attack type"
                value={kind}
                onChange={(e) => K(e.target.value)}
              >
                {Object.entries({
                  all: radarMode ? "Layer 3/4 DDoS" : "All attack types",
                  l3: "Layer 3/4 DDoS",
                  l7: "Layer 7 DDoS",
                  bot: "Bot traffic",
                  sensor: "Local sensors",
                })
                  .filter(([k]) => !radarMode || k !== "l3" || kind === "l3")
                  .map(([k, n]) => (
                    <option key={k} value={k}>
                      {n}
                    </option>
                  ))}
              </select>
              <ChevronDown size={12} />
            </label>
            <label>
              <Clock3 size={14} />
              <select
                aria-label="Time range"
                value={range}
                onChange={(e) => R(e.target.value)}
              >
                <option value="24h">Last 24 hours</option>
                <option value="7d">Last 7 days</option>
              </select>
              <ChevronDown size={12} />
            </label>
          </div>
        </section>
        {error && <p role="alert">Telemetry unavailable. Reconnecting…</p>}
        {d.status && <p role="status">{d.status}</p>}
        <div className="kpis">
          {kpis.map(({ label, value, detail, icon: Icon, color }, i) => (
            <article
              key={label}
              style={{ "--accent": colors[color] } as React.CSSProperties}
            >
              <div className="klabel">
                <Icon size={15} />
                {label}
              </div>
              <strong>{value}</strong>
              <small>{detail}</small>
              <svg viewBox="0 0 92 32" className="spark" aria-hidden="true">
                <polyline
                  points={d.series
                    .filter((_, j) => j % 2 === i % 2)
                    .map(
                      (p, j, a) =>
                        `${(j * 91) / Math.max(1, a.length - 1)},${31 - (p.value / (d.peak || 1)) * 27}`,
                    )
                    .join(" ")}
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.4"
                />
              </svg>
            </article>
          ))}
        </div>
        <div className="primary">
          <section className="panel">
            <div className="panelhead">
              <Globe2 />
              <h2>Global attack map</h2>
              <span className="source">
                <i />
                {d.source === "demo" ? "DEMO DATA" : d.source.toUpperCase()}
              </span>
            </div>
            <World pairs={d.pairs} />
            <div className="mapfoot">
              <span>
                <i className="led" /> {d.pairs.length} observed routes
              </span>
              <span>UTC {time(clock / 1000)}</span>
            </div>
          </section>
          <section className="panel" id="feed">
            <div className="panelhead">
              <Terminal />
              <h2>Event feed</h2>
              <button
                className="pause"
                title={pause ? "Resume feed" : "Pause feed"}
                onClick={() => {
                  if (!pause) F(d.feed);
                  P(!pause);
                }}
              >
                {pause ? <Play size={13} /> : <Pause size={13} />}
              </button>
            </div>
            <div className="feed">
              {entries.length === 0 && <p>Waiting for observations…</p>}
              {entries.slice(0, 20).map((e) => (
                <div className="entry" key={e.id}>
                  <i className={"mark " + e.severity} />
                  <div>
                    <b>{e.vector}</b>
                    <small>
                      {e.source === "radar" && !e.origin ? (
                        "Global aggregate"
                      ) : (
                        <>
                          {e.origin ? country(e.origin) : "Unknown origin"}{" "}
                          <span>→</span>{" "}
                          {e.target ? country(e.target) : "Unknown target"}
                        </>
                      )}
                    </small>
                  </div>
                  <aside>
                    <time>{time(e.ts)}</time>
                    <em className={e.severity}>{e.severity}</em>
                  </aside>
                </div>
              ))}
            </div>
            <div className="feedfoot">
              <AudioLines size={13} />
              {pause
                ? "Feed paused"
                : live
                  ? "Streaming telemetry"
                  : "Reconnecting"}
              <span>UTC</span>
            </div>
          </section>
        </div>
        <section id="analytics" className="panel activity">
          <div className="panelhead">
            <ChartNoAxesCombined />
            <h2>Attack activity</h2>
            <span className="chartkey">
              <i />
              {radar ? d.unit : "Event volume"}
            </span>
          </div>
          <div className="plot">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={d.series}
                margin={{ left: -12, right: 18, top: 12, bottom: 0 }}
              >
                <defs>
                  <linearGradient id="fill" x1="0" x2="0" y1="0" y2="1">
                    <stop stopColor="#30c5b6" stopOpacity=".3" />
                    <stop offset="1" stopColor="#30c5b6" stopOpacity="0" />
                  </linearGradient>
                </defs>
                <CartesianGrid
                  stroke="#263137"
                  strokeDasharray="3 5"
                  vertical={false}
                />
                <XAxis
                  dataKey="ts"
                  tickFormatter={(n) =>
                    range === "24h"
                      ? time(n).slice(0, 5)
                      : new Date(n * 1000).toISOString().slice(5, 10)
                  }
                  minTickGap={55}
                />
                <YAxis
                  tickFormatter={(n) => (n >= 1000 ? n / 1000 + "k" : n)}
                />
                <Tooltip
                  contentStyle={{
                    background: "#111a20",
                    borderColor: "#33444b",
                  }}
                  labelFormatter={(n) =>
                    new Date(Number(n) * 1000).toUTCString()
                  }
                />
                <Area
                  isAnimationActive={false}
                  type="monotone"
                  dataKey="value"
                  stroke="#46d9c8"
                  strokeWidth={2}
                  fill="url(#fill)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </section>
        <div className="rankings">
          {[
            ["Top origins", d.origins, RadioTower],
            ["Top targets", d.targets, Target],
            [
              radar && kind === "l7" ? "Mitigation products" : "Attack vectors",
              d.vectors,
              Layers3,
            ],
          ].map(([name, raw, Icon]: any, i) => (
            <section className="panel" key={name}>
              <div className="panelhead">
                <Icon />
                <h2>{name}</h2>
              </div>
              <div className="ranks">
                {raw.slice(0, 5).map((r: Rank) => (
                  <div key={r.name}>
                    <label>
                      {i < 2 ? country(r.name) : r.name}
                      <span>
                        {fmt(r.value)}
                        {radar ? "%" : ""}
                      </span>
                    </label>
                    <div className="track">
                      <i
                        style={{
                          width: (r.value / raw[0].value) * 100 + "%",
                          background: colors[i],
                        }}
                      />
                    </div>
                  </div>
                ))}
                {!raw.length && <small>No observations in this window</small>}
              </div>
            </section>
          ))}
        </div>
        <footer>
          <Database size={13} />{" "}
          {d.source === "demo"
            ? "Simulated telemetry"
            : radar
              ? "Cloudflare Radar"
              : "Local sensor telemetry"}{" "}
          <span>Signal Atlas / Attack Radar</span>
        </footer>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
