import React, { useMemo, useState } from "react";
import { geoNaturalEarth1, geoPath, geoCentroid } from "d3-geo";
import { feature } from "topojson-client";
import atlas from "world-atlas/countries-110m.json";
import iso from "i18n-iso-countries";
import { Plus, Minus, LocateFixed, Globe2 } from "lucide-react";
import { Pair, colors, country } from "./types";
const projection = geoNaturalEarth1().scale(130).translate([380, 202]);
const path = geoPath(projection);
const countries = (
  feature(atlas as any, atlas.objects.countries as any) as any
).features.filter((f: any) => f.id !== "010");
const points = new Map<string, [number, number]>();
for (const f of countries) {
  const code = iso.numericToAlpha2(f.id);
  if (code) points.set(code, projection(geoCentroid(f))!);
}
for (const [code, coord] of Object.entries({
  US: [-98, 38],
  CN: [105, 35],
  RU: [70, 56],
  FR: [2, 47],
  GB: [-2, 53],
  SG: [104, 1],
  JP: [138, 37],
}))
  points.set(code, projection(coord as [number, number])!);
export function World({ pairs }: { pairs: Pair[] }) {
  const [zoom, z] = useState(1),
    [offset, pan] = useState([0, 0]);
  const drag = React.useRef<number[] | null>(null);
  const geography = useMemo(
    () =>
      countries.map((f: any, i: number) => <path key={i} d={path(f) || ""} />),
    [],
  );
  return (
    <div className="map">
      <svg
        viewBox="0 0 760 350"
        aria-label="Global attack routes"
        role="img"
        onPointerDown={(e) => {
          drag.current = [e.clientX, e.clientY, ...offset];
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          if (drag.current) {
            const [x, y, a, b] = drag.current;
            const k = 760 / e.currentTarget.clientWidth;
            pan([a + (e.clientX - x) * k, b + (e.clientY - y) * k]);
          }
        }}
        onPointerUp={() => (drag.current = null)}
        onPointerCancel={() => (drag.current = null)}
      >
        <defs>
          <pattern
            id="dots"
            width="3.4"
            height="3.4"
            patternUnits="userSpaceOnUse"
          >
            <circle cx="1.7" cy="1.7" r="1.15" fill="#52777b" />
          </pattern>
          <filter id="glow">
            <feGaussianBlur stdDeviation="2.5" />
          </filter>
        </defs>
        <g
          transform={`translate(${380 + offset[0]},${175 + offset[1]}) scale(${zoom}) translate(-380,-175)`}
        >
          <g fill="url(#dots)" stroke="#34575a" strokeWidth=".32">
            {geography}
          </g>
          {pairs.slice(0, 16).map((p, i) => {
            const a = points.get(p.origin),
              b = points.get(p.target);
            if (!a || !b) return null;
            const d = `M ${a} Q ${(a[0] + b[0]) / 2} ${Math.min(a[1], b[1]) - 20 - Math.abs(a[0] - b[0]) * 0.16} ${b}`;
            const c = colors[i % 4];
            return (
              <g key={p.origin + p.target} stroke={c}>
                <title>
                  {country(p.origin)} → {country(p.target)}
                </title>
                <path d={d} fill="none" opacity=".76" strokeWidth="1.1" />
                <circle r="2" fill={c}>
                  <animateMotion
                    dur={`${3 + (i % 3)}s`}
                    repeatCount="indefinite"
                    path={d}
                  />
                </circle>
                {[a, b].map(([x, y], j) => (
                  <g key={j}>
                    <circle cx={x} cy={y} r="7" opacity=".12" fill={c} />
                    <circle cx={x} cy={y} r="3" fill={c} strokeWidth=".8" />
                  </g>
                ))}
              </g>
            );
          })}
        </g>
      </svg>
      <span className="projection">
        <Globe2 size={12} /> WORLD PROJECTION
      </span>
      <div className="maptools">
        {[
          [Plus, () => z(Math.min(3, zoom + 0.3)), "Zoom in"],
          [Minus, () => z(Math.max(0.7, zoom - 0.3)), "Zoom out"],
          [
            LocateFixed,
            () => {
              pan([0, 0]);
              z(1);
            },
            "Reset map",
          ],
        ].map(([Icon, fn, title]: any) => (
          <button key={title} title={title} aria-label={title} onClick={fn}>
            <Icon size={14} />
          </button>
        ))}
      </div>
    </div>
  );
}
