// The map's layers: one vector source per drawn pack layer, made in the page by the engine
// (engine-emitted MVT, docs/sandbox.md, "How it works"), each styled by what it is (water, land,
// borders, parks, postcodes, points), and a label source named in the chosen language under the
// chosen worldview. A worldview or theme switch is a paint change (each feature carries `differ`, the
// views that give it another country or admin-1); a language or worldview switch reloads the label
// tiles only, which the engine names locally: geometry is never fetched again.
//
// Every area layer has a fill that shows only under the pointer and for the open area, so counties
// and districts drawn as lines can be pointed at too.

import type { ExpressionSpecification, LayerSpecification, SourceSpecification } from "maplibre-gl";
import type { TileLayer } from "placewise";

import type { MapColors } from "./colors";

/** The worldview codes: Natural Earth's 31 points of view, the decision register's view codes
 * (docs/worldviews.md). */
export const VIEWS = [
  "AR", "BD", "BR", "CN", "DE", "EG", "ES", "FR", "GB", "GR", "ID", "IL", "IN", "IT", "JP", "KO",
  "MA", "NL", "NP", "PK", "PL", "PS", "PT", "RU", "SA", "SE", "TR", "TW", "UA", "US", "VN",
];

/** Each view code's country, for titles when no register is served (the register's own names win). */
export const VIEW_NAMES: Record<string, string> = {
  AR: "Argentina", BD: "Bangladesh", BR: "Brazil", CN: "China", DE: "Germany", EG: "Egypt", ES: "Spain",
  FR: "France", GB: "United Kingdom", GR: "Greece", ID: "Indonesia", IL: "Israel", IN: "India", IT: "Italy",
  JP: "Japan", KO: "South Korea", MA: "Morocco", NL: "Netherlands", NP: "Nepal", PK: "Pakistan", PL: "Poland",
  PS: "Palestine", PT: "Portugal", RU: "Russia", SA: "Saudi Arabia", SE: "Sweden", TR: "Turkey", TW: "Taiwan",
  UA: "Ukraine", US: "United States", VN: "Vietnam", de_facto: "De facto: who administers the ground",
};

/** What a layer is, for its style and its default visibility. */
export type Role =
  | "land" | "disputed" | "water" | "admin1" | "admin2" | "locality" | "park" | "postal"
  | "timezone" | "region" | "place" | "airport" | "town" | "notable" | "postcode-point" | "park-point" | "point";

export function role(layer: TileLayer): Role {
  const n = layer.layer;
  if (layer.kind === "point") {
    if (n === "airports") return "airport";
    if (n === "notable") return "notable";
    if (n === "towns") return "town";
    if (n === "postal" || n === "post_offices") return "postcode-point";
    if (n === "park_points") return "park-point";
    if (n === "cities" || n === "populated_places" || n === "neighbourhoods") return "place";
    return "point";
  }
  if (n === "countries") return "land";
  if (n === "worldviews") return "disputed";
  if (["marine", "lakes", "reservoirs", "rivers"].includes(n) || n.startsWith("water")) return "water";
  if (["admin1", "states", "provinces"].includes(n)) return "admin1";
  if (["admin2", "counties", "cd", "districts"].includes(n) || /^admin[2-9]/.test(n)) return "admin2";
  if (n.startsWith("parks")) return "park";
  if (["zcta", "fsa", "pincodes", "postal_cities"].includes(n)) return "postal";
  if (n === "timezones") return "timezone";
  if (["regions", "cbsa", "csa", "cma"].includes(n)) return "region";
  return "locality";
}

/** What people switch on and off: each a role or a few. */
export interface LayerGroup {
  id: string;
  title: string;
  note: string;
  roles: Role[];
  on: boolean;
}
export const LAYER_GROUPS: LayerGroup[] = [
  { id: "land", title: "Countries", note: "", roles: ["land"], on: true },
  { id: "disputed", title: "Disputed areas", note: "hatched; orange where the worldview differs from de facto", roles: ["disputed"], on: true },
  { id: "admin1", title: "States and provinces", note: "", roles: ["admin1"], on: true },
  { id: "admin2", title: "Counties and districts", note: "from zoom 5", roles: ["admin2"], on: true },
  { id: "locality", title: "Municipal boundaries", note: "where a country publishes them", roles: ["locality"], on: true },
  { id: "place", title: "Cities", note: "", roles: ["place"], on: true },
  { id: "town", title: "Towns and villages", note: "its own pack", roles: ["town"], on: false },
  { id: "water", title: "Water", note: "", roles: ["water"], on: true },
  { id: "park", title: "Parks", note: "from zoom 7", roles: ["park", "park-point"], on: true },
  { id: "postal", title: "Postcodes", note: "from zoom 5, packs of their own", roles: ["postal", "postcode-point"], on: false },
  { id: "region", title: "Metro areas and regions", note: "", roles: ["region"], on: false },
  { id: "timezone", title: "Time zones", note: "", roles: ["timezone"], on: false },
  { id: "airport", title: "Airports", note: "", roles: ["airport"], on: false },
  { id: "notable", title: "Notable places", note: "its own pack", roles: ["notable", "point"], on: false },
];

export const groupOf = (layer: TileLayer): LayerGroup => {
  const r = role(layer);
  return LAYER_GROUPS.find((g) => g.roles.includes(r))!;
};

/** Layers left off with their group on: their points or lines double another layer's. */
const QUIET = ["places", "csd", "postal_cities", "villages"];
export const shownByDefault = (layer: TileLayer): boolean => groupOf(layer).on && !QUIET.includes(layer.layer);

/** Whether a pack's data is share-alike (ODbL, CC BY-SA): `-sa` packs. */
export function shareAlike(pack: string, licences: string[] = []): boolean {
  return /-sa$/.test(pack) || licences.some((l) => /^(ODbL|CC-BY-SA)/i.test(l));
}

export const sourceId = (key: string) => `geo:${key}`;

/** A layer's parts that can be pointed at. */
export const hitLayer = (key: string) => `${key}#hit`;

/** `differ` holds `|VIEW|` when the view gives the feature another country or admin-1. */
function differs(view: string): ExpressionSpecification | boolean {
  if (view === "de_facto") return false;
  return ["in", `|${view}|`, ["coalesce", ["get", "differ"], ""]];
}

const unless = (view: string, then: string, otherwise: string): ExpressionSpecification | string =>
  view === "de_facto" ? otherwise : (["case", differs(view), then, otherwise] as unknown as ExpressionSpecification);

/** Diagonal stripes for disputed areas: thin one way where the view agrees with de facto, broad the
 * other way where it differs, so the two differ without their colours. */
export function hatchImages(c: MapColors): Record<string, { width: number; height: number; data: Uint8Array }> {
  const size = 12;
  const make = (hex: string, stripe: number, back: boolean) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
    const data = new Uint8Array(size * size * 4);
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        if ((back ? x - y + size : x + y) % size < stripe) data.set([r, g, b, 215], (y * size + x) * 4);
      }
    }
    return { width: size, height: size, data };
  };
  return { "hatch-agree": make(c.agree, 1, false), "hatch-differ": make(c.differ, 3, true) };
}

const zoomed = (...stops: number[]) => ["interpolate", ["linear"], ["zoom"], ...stops] as unknown as ExpressionSpecification;

/** The style layers of one drawn layer, bottom to top within it. `lit`: one of its areas has been
 * pointed at or opened. Before that its highlight has a constant opacity of 0, which MapLibre skips
 * (and can still be pointed at); one that reads each area's state is drawn even when nothing shows. */
export function styleLayers(layer: TileLayer, view: string, c: MapColors, lit = false): LayerSpecification[] {
  const base = { source: sourceId(layer.key), "source-layer": layer.key };
  const id = (part: string) => `${layer.key}#${part}`;
  const line = (part: string, paint: object) => ({ id: id(part), type: "line", ...base, layout: { "line-join": "round" }, paint });
  const fill = (part: string, paint: object) => ({ id: id(part), type: "fill", ...base, paint });
  // nothing differs from de facto itself: not drawn at all
  const differing = { "line-color": unless(view, c.differ, "rgba(0,0,0,0)"), "line-opacity": view === "de_facto" ? 0 : 1 };
  const state = (name: string) => ["boolean", ["feature-state", name], false];
  const hit = [
    fill("hit", { "fill-color": c.accent, "fill-opacity": lit ? ["case", state("hover"), 0.16, state("open"), 0.07, 0] : 0 }),
    line("open", { "line-color": c.accent, "line-width": ["case", state("open"), 2.2, 1.2], "line-opacity": lit ? ["case", state("open"), 1, state("hover"), 0.8, 0] : 0 }),
  ];
  const specs = ((): object[] => {
    const r = role(layer);
    switch (r) {
      case "land":
        return [
          fill("fill", { "fill-color": c.land }),
          line("differ", { ...differing, "line-width": 2.5 }),
          line("line", { "line-color": c.border, "line-width": zoomed(1, 0.5, 6, 1.5) }),
          ...hit,
        ];
      case "disputed":
        return [
          fill("fill", { "fill-color": unless(view, c.differ, c.agree), "fill-opacity": 0.14 }),
          fill("hatch", { "fill-pattern": unless(view, "hatch-differ", "hatch-agree") }),
          line("line", { "line-color": unless(view, c.differ, c.agree), "line-width": 1.4, "line-dasharray": [3, 2] }),
          ...hit,
        ];
      case "water":
        return [fill("fill", { "fill-color": layer.layer === "marine" ? c.sea : c.water }), ...hit];
      case "admin1":
        return [
          line("differ", { ...differing, "line-width": 2 }),
          line("line", { "line-color": c.admin1, "line-width": zoomed(3, 0.5, 8, 1.2), "line-opacity": zoomed(2, 0.25, 4, 0.9) }),
          ...hit,
        ];
      case "admin2":
        return [line("line", { "line-color": c.admin2, "line-width": zoomed(5, 0.4, 10, 1), "line-opacity": zoomed(4, 0, 5.5, 1) }), ...hit];
      case "park":
        return [
          fill("fill", { "fill-color": c.park, "fill-opacity": 0.45 }),
          line("line", { "line-color": c.parkLine, "line-width": 0.6 }),
          ...hit,
        ];
      case "postal":
        return [line("line", { "line-color": c.postal, "line-width": zoomed(6, 0.4, 11, 1.1) }), ...hit];
      case "timezone":
        return [line("line", { "line-color": c.timezone, "line-width": 1.2, "line-dasharray": [2, 2] })];
      case "region":
        return [line("line", { "line-color": c.region, "line-width": 1, "line-dasharray": [1, 1.5] })];
      case "locality":
        return [
          fill("fill", { "fill-color": c.localityFill, "fill-opacity": 0.3 }),
          line("line", { "line-color": c.locality, "line-width": 0.5 }),
          ...hit,
        ];
      default: {
        const colors: Partial<Record<Role, string>> = {
          airport: c.airport, notable: c.notable, "postcode-point": c.postal, "park-point": c.parkLine,
        };
        return [
          {
            id: id("circle"), type: "circle", ...base,
            paint: {
              "circle-radius": zoomed(2, 0.8, 7, 1.5, 9, 2.4, 12, 4),
              "circle-color": colors[r] ?? c.point,
              "circle-opacity": zoomed(2, 0.3, 7, 0.55, 10, 0.9),
              "circle-stroke-color": c.pointRing,
              "circle-stroke-width": zoomed(6, 0, 9, 1),
            },
          },
        ];
      }
    }
  })();
  return specs as LayerSpecification[];
}

/** Drawing order: sea, land, water, areas, lines, disputed areas, points. */
const ORDER: Role[] = [
  "land", "water", "park", "locality", "postal", "region", "timezone", "admin2", "admin1", "disputed",
  "postcode-point", "park-point", "town", "point", "notable", "place", "airport",
];
export const orderOf = (layer: TileLayer): number => {
  const i = ORDER.indexOf(role(layer)) * 10;
  return layer.layer === "marine" ? i - 15 : i; // the sea lies under the land
};

export const drawOrder = (layers: TileLayer[]): TileLayer[] => [...layers].sort((a, b) => orderOf(a) - orderOf(b));

/** A vector source over the engine's tiles of one layer. A region's layers start at zoom 4: below it
 * their pack is open only for a moment. */
export function layerSource(layer: TileLayer): SourceSpecification {
  return {
    type: "vector",
    tiles: [`pw://geo/${encodeURIComponent(layer.key)}/{z}/{x}/{y}`],
    minzoom: layer.pack.startsWith("world") ? 0 : 4,
    maxzoom: 14,
    promoteId: { [layer.key]: "id" },
  } as SourceSpecification;
}

/** The label source's tile URL: the language, the worldview and the layers labelled. */
export function labelTiles(view: string, lang: string, keys: string[]): string[] {
  const q = new URLSearchParams({ wv: view, lang, layers: keys.join(",") });
  return [`pw://labels/{z}/{x}/{y}?${q}`];
}

const POINT_LAYERS = ["cities", "populated_places", "towns", "airports", "notable", "park_points", "postal", "post_offices", "neighbourhoods"];

/** The labels: sized by what they name, water in italic blue. */
export function labelLayer(c: MapColors): LayerSpecification {
  const kind = ["get", "kind"];
  return {
    id: "labels",
    type: "symbol",
    source: "labels",
    "source-layer": "labels",
    // disputed areas and reservoirs are named once there is room for them
    filter: [">=", ["zoom"], ["match", kind, "worldviews", 4, "reservoirs", 7, 0]],
    layout: {
      "text-field": ["get", "name"],
      "text-font": ["sans-serif"],
      "text-size": ["match", kind, "countries", 13, "marine", 12, ["admin1", "states", "provinces"], 11, ["cities", "populated_places"], 11, 10],
      "text-max-width": 8,
      "symbol-sort-key": ["-", 0, ["coalesce", ["get", "rank"], 0]],
      "text-padding": 4,
      // a point's name beside its dot, an area's on it
      "text-variable-anchor": ["top", "bottom", "left", "right"],
      "text-radial-offset": ["match", kind, POINT_LAYERS, 0.45, -0.6],
    },
    paint: {
      "text-color": ["match", kind, ["marine", "lakes", "reservoirs", "rivers"], c.labelWater, "countries", c.labelStrong, c.label],
      "text-halo-color": c.halo,
      "text-halo-width": 1.3,
    },
  } as unknown as LayerSpecification;
}
