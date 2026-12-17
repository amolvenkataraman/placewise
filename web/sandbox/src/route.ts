// The Sandbox's hash route: what the page shows, in a URL that can be shared or bookmarked.
//
//   #decision=0014&wv=CN          a decision register entry: fly to its focus and open it
//   #ql=Kalapani&wv=IN            a quick-link: fly to it and inspect its point under every view
//   #lat=46.5&lon=35.5&z=5&wv=RU  a place on the map
//   #5/46.5/35.5                  MapLibre's own hash form (zoom/lat/lon), still read
//
// `wv` is the worldview the map and the inspector use (absent: de_facto); `lang` the language the
// labels and answers are named in (absent: local, each place's own language).

export interface Route {
  decision?: string;
  ql?: string;
  lat?: number;
  lon?: number;
  z?: number;
  wv: string;
  lang?: string;
}

export const DE_FACTO = "de_facto";
export const LOCAL = "local";

function finite(value: string | null): number | undefined {
  if (value === null || value.trim() === "") return undefined;
  const n = Number(value);
  return Number.isFinite(n) ? n : undefined;
}

export function parseHash(hash: string): Route {
  const text = hash.replace(/^#/, "");
  const legacy = /^(-?[\d.]+)\/(-?[\d.]+)\/(-?[\d.]+)/.exec(text);
  if (legacy) {
    return { z: Number(legacy[1]), lat: Number(legacy[2]), lon: Number(legacy[3]), wv: DE_FACTO };
  }
  const params = new URLSearchParams(text);
  const decision = params.get("decision")?.trim();
  const wv = params.get("wv")?.trim();
  const lang = params.get("lang")?.trim();
  const ql = params.get("ql")?.trim();
  return {
    ql: ql || undefined,
    lang: lang && /^(local|[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*)$/.test(lang) && lang !== LOCAL ? lang : undefined,
    decision: decision || undefined,
    lat: finite(params.get("lat")),
    lon: finite(params.get("lon")),
    z: finite(params.get("z")),
    wv: wv && /^([A-Z]{2}|de_facto)$/.test(wv) ? wv : DE_FACTO,
  };
}

export function formatHash(route: Route): string {
  const parts: string[] = [];
  if (route.decision) {
    parts.push(`decision=${encodeURIComponent(route.decision)}`);
  } else if (route.ql) {
    parts.push(`ql=${encodeURIComponent(route.ql)}`);
  } else if (route.lat !== undefined && route.lon !== undefined) {
    parts.push(`lat=${route.lat.toFixed(4)}`, `lon=${route.lon.toFixed(4)}`);
    if (route.z !== undefined) parts.push(`z=${route.z.toFixed(2).replace(/\.?0+$/, "")}`);
  }
  if (route.wv && route.wv !== DE_FACTO) parts.push(`wv=${route.wv}`);
  if (route.lang && route.lang !== LOCAL) parts.push(`lang=${encodeURIComponent(route.lang)}`);
  return parts.length ? `#${parts.join("&")}` : "#";
}
