// The Sandbox's hash route: what the page shows, in a URL that can be shared or bookmarked.
//
//   #decision=0014&wv=CN          a decision register entry: fly to its focus and open it
//   #ql=Kalapani&wv=IN            a quick-link: fly to it and inspect its point under every view
//   #lat=46.5&lon=35.5&z=5&wv=RU  a place on the map
//   #area=49,30,50,31             an area (#12): a box south,west,north,east, or a polygon
//                                 p:lon lat,lon lat,... (one ring); inspected as a whole
//   #5/46.5/35.5                  MapLibre's own hash form (zoom/lat/lon), still read
//
// `wv` is the worldview the map and the inspector use (absent: de_facto); `vs` the one compared with
// it, on the right of the divider (absent: no comparison); `lang` the language the
// labels and answers are named in (absent: local, each place's own language).

import { DE_FACTO, LOCAL } from "@placewise/map/views"; // a subpath Node can read: this file runs in the tests

export interface Route {
  decision?: string;
  ql?: string;
  lat?: number;
  lon?: number;
  z?: number;
  area?: string;
  wv: string;
  vs?: string;
  lang?: string;
}

export { DE_FACTO, LOCAL };

function finite(value: string | null): number | undefined {
  if (value === null || value.trim() === "") return undefined;
  const n = Number(value);
  return Number.isFinite(n) ? n : undefined;
}

function view(value: string | null): string | undefined {
  const code = value?.trim();
  return code && /^([A-Z]{2}|de_facto)$/.test(code) ? code : undefined;
}

export function parseHash(hash: string): Route {
  const text = hash.replace(/^#/, "");
  const legacy = /^(-?[\d.]+)\/(-?[\d.]+)\/(-?[\d.]+)/.exec(text);
  if (legacy) {
    return { z: Number(legacy[1]), lat: Number(legacy[2]), lon: Number(legacy[3]), wv: DE_FACTO };
  }
  const params = new URLSearchParams(text);
  const decision = params.get("decision")?.trim();
  const wv = view(params.get("wv"));
  const lang = params.get("lang")?.trim();
  const ql = params.get("ql")?.trim();
  const area = params.get("area")?.trim();
  return {
    ql: ql || undefined,
    area: area && parseArea(area) ? area : undefined,
    lang: lang && /^(local|[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*)$/.test(lang) && lang !== LOCAL ? lang : undefined,
    decision: decision || undefined,
    lat: finite(params.get("lat")),
    lon: finite(params.get("lon")),
    z: finite(params.get("z")),
    wv: wv ?? DE_FACTO,
    vs: view(params.get("vs")),
  };
}

export function formatHash(route: Route): string {
  const parts: string[] = [];
  if (route.decision) {
    parts.push(`decision=${encodeURIComponent(route.decision)}`);
  } else if (route.ql) {
    parts.push(`ql=${encodeURIComponent(route.ql)}`);
  } else if (route.area) {
    parts.push(`area=${encodeURIComponent(route.area).replace(/%2C/g, ",").replace(/%3A/g, ":")}`);
  } else if (route.lat !== undefined && route.lon !== undefined) {
    parts.push(`lat=${route.lat.toFixed(4)}`, `lon=${route.lon.toFixed(4)}`);
    if (route.z !== undefined) parts.push(`z=${route.z.toFixed(2).replace(/\.?0+$/, "")}`);
  }
  if (route.wv && route.wv !== DE_FACTO) parts.push(`wv=${route.wv}`);
  if (route.vs) parts.push(`vs=${route.vs}`);
  if (route.lang && route.lang !== LOCAL) parts.push(`lang=${encodeURIComponent(route.lang)}`);
  return parts.length ? `#${parts.join("&")}` : "#";
}

/** An area as the engine takes it (`lookupArea`): a box [south, west, north, east], or a GeoJSON
 * Polygon of one ring; null when the text isn't one. */
export function parseArea(text: string): [number, number, number, number] | { type: "Polygon"; coordinates: number[][][] } | null {
  if (text.startsWith("p:")) {
    const ring = text
      .slice(2)
      .split(",")
      .map((v) => v.trim().split(/\s+/).map(Number));
    if (ring.length < 3 || ring.some((v) => v.length !== 2 || !v.every(Number.isFinite))) return null;
    return { type: "Polygon", coordinates: [ring] };
  }
  const box = text.split(",").map(Number);
  return box.length === 4 && box.every(Number.isFinite) ? (box as [number, number, number, number]) : null;
}

/** The hash text of an area: a box, or a polygon's ring of [lon, lat]. */
export function formatArea(area: [number, number, number, number] | number[][]): string {
  const r = (v: number) => String(Number(v.toFixed(5)));
  if (area.length === 4 && typeof area[0] === "number") return (area as number[]).map(r).join(",");
  return `p:${(area as number[][]).map(([x, y]) => `${r(x)} ${r(y)}`).join(",")}`;
}
