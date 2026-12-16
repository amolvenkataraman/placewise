// The map's layers: countries, admin1, water and the disputed areas, the same styles over each
// rendering path (GeoJSON sources are one per layer; vector tiles hold every layer in one source).
// Disputed areas are tinted, hatched and outlined with a dashed line, so they stand out at any zoom.

import type { ExpressionSpecification, LayerSpecification } from "maplibre-gl";

/** The pack layers the Sandbox draws, bottom to top. */
export const LAYERS = ["marine", "lakes", "countries", "admin1", "worldviews"] as const;

/** The decision register's view codes: Natural Earth's points of view (the `adm0_a3_<view>` fields), without its empty UN and WB columns, which are not offered (docs/worldviews.md). */
export const VIEWS = [
  "ar", "bd", "br", "cn", "de", "eg", "es", "fr", "gb", "gr", "id", "il", "in", "it", "jp", "ko",
  "ma", "nl", "np", "pk", "pl", "ps", "pt", "ru", "sa", "se", "tr", "tw", "ua", "us", "vn",
];

const AGREE = "#3f8a4e";
const DIFFER = "#c8423b";

/** The Natural Earth column suffix for a worldview code ("CN" -> "cn"); de_facto for any other. */
export function neView(view: string): string {
  const lower = view.toLowerCase();
  return VIEWS.includes(lower) ? lower : "de_facto";
}

function agrees(view: string): ExpressionSpecification {
  return ["==", ["get", `adm0_a3_${neView(view)}`], ["get", "adm0_a3"]];
}

/** Disputed areas: green where the view agrees with the de facto country, red where it differs. */
export function worldviewColor(view: string): ExpressionSpecification | string {
  if (neView(view) === "de_facto") return AGREE;
  return ["case", agrees(view), AGREE, DIFFER];
}

/** The hatch image of a disputed area under `view` (see addHatches). */
export function worldviewPattern(view: string): ExpressionSpecification | string {
  if (neView(view) === "de_facto") return "hatch-agree";
  return ["case", agrees(view), "hatch-agree", "hatch-differ"];
}

/** Diagonal hatch images for the disputed areas, one per colour, made in the page. */
export function hatchImages(): Record<string, { width: number; height: number; data: Uint8Array }> {
  const size = 12;
  const make = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
    const data = new Uint8Array(size * size * 4);
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const d = (x + y) % size; // a 2 px line every `size` px, wrapping across tiles
        if (d < 2) data.set([r, g, b, 230], (y * size + x) * 4);
      }
    }
    return { width: size, height: size, data };
  };
  return { "hatch-agree": make(AGREE), "hatch-differ": make(DIFFER) };
}

/** The styles of the layers `present` holds (every layer when it is null), bottom to top. */
export function layerStyles(tiled: string | null, view: string, present: Set<string> | null = null) {
  const src = (layer: string) => (tiled ? { source: tiled, "source-layer": layer } : { source: layer });
  const styles = [
    { id: "marine-fill", type: "fill", ...src("marine"), paint: { "fill-color": "#b5cde4" } },
    { id: "countries-fill", type: "fill", ...src("countries"), paint: { "fill-color": "#f4f1ea" } },
    { id: "lakes-fill", type: "fill", ...src("lakes"), paint: { "fill-color": "#b5cde4" } },
    {
      id: "admin1-line",
      type: "line",
      ...src("admin1"),
      paint: {
        "line-color": "#a89f91",
        "line-width": 0.6,
        "line-opacity": ["interpolate", ["linear"], ["zoom"], 1, 0.25, 4, 1],
      },
    },
    {
      id: "countries-line",
      type: "line",
      ...src("countries"),
      paint: { "line-color": "#6b6357", "line-width": 1.2 },
    },
    {
      // a soft solid stroke under the rest, so islands a pixel wide still show as a coloured dot
      id: "worldviews-halo",
      type: "line",
      ...src("worldviews"),
      paint: { "line-color": worldviewColor(view), "line-width": 6, "line-opacity": 0.45, "line-blur": 1 },
    },
    {
      id: "worldviews-fill",
      type: "fill",
      ...src("worldviews"),
      paint: { "fill-color": worldviewColor(view), "fill-opacity": 0.18 },
    },
    {
      id: "worldviews-hatch",
      type: "fill",
      ...src("worldviews"),
      paint: { "fill-pattern": worldviewPattern(view) },
    },
    {
      id: "worldviews-line",
      type: "line",
      ...src("worldviews"),
      paint: { "line-color": worldviewColor(view), "line-width": 1.6, "line-dasharray": [3, 2] },
    },
  ] as (LayerSpecification & { source: string; "source-layer"?: string })[];
  return styles.filter((style) => !present || present.has(style["source-layer"] ?? style.source)) as LayerSpecification[];
}

/** Repaints the disputed areas for `view`: a paint change on data already in the page. */
export function paintWorldview(
  map: { getLayer(id: string): unknown; setPaintProperty(id: string, name: string, value: unknown): void },
  view: string,
) {
  if (!map.getLayer("worldviews-fill")) return;
  map.setPaintProperty("worldviews-fill", "fill-color", worldviewColor(view));
  map.setPaintProperty("worldviews-hatch", "fill-pattern", worldviewPattern(view));
  map.setPaintProperty("worldviews-line", "line-color", worldviewColor(view));
  map.setPaintProperty("worldviews-halo", "line-color", worldviewColor(view));
}
