export type Pair = { origin: string; target: string; value: number };
export type Rank = { name: string; value: number };
export type Entry = {
  id: string | number;
  ts: number;
  origin?: string;
  target?: string;
  vector: string;
  severity: string;
  kind: string;
  source: string;
};
export type Data = {
  source: string;
  updated: number | null;
  unit: string;
  total: number | null;
  peak: number | null;
  bucketHours: number;
  countries: number;
  origins: Rank[];
  targets: Rank[];
  vectors: Rank[];
  pairs: Pair[];
  feed: Entry[];
  series: { ts: number; value: number }[];
  status?: string;
  botShare?: number;
};
const names = new Intl.DisplayNames(["en"], { type: "region" });
export const country = (code: string) =>
  /^[A-Z]{2}$/.test(code) ? names.of(code) || code : code;
export const time = (ts: number) =>
  new Date(ts * 1000).toISOString().slice(11, 19);
export const colors = ["#f49a58", "#42d5cb", "#a994ff", "#f17085"];
