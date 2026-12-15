// The map's layers: countries, admin1, water and the disputed areas, the same styles over each
// rendering path (GeoJSON sources are one per layer; vector tiles hold every layer in one source).

import type { ExpressionSpecification, LayerSpecification } from "maplibre-gl";

/** The pack layers the Sandbox draws, bottom to top. */
export const LAYERS = ["marine", "lakes", "countries", "admin1", "worldviews"] as const;

/** Natural Earth's points of view: the `adm0_a3_<view>` fields of countries and disputed areas. */
export const VIEWS = [
  "ar", "bd", "br", "cn", "de", "eg", "es", "fr", "gb", "gr", "id", "il", "in", "it", "jp", "ko",
  "ma", "nl", "np", "pk", "pl", "ps", "pt", "ru", "sa", "se", "tr", "tw", "ua", "un", "us", "vn", "wb",
];

/** Disputed areas: green where the view agrees with the de facto country, red where it differs. */
export function worldviewColor(view: string): ExpressionSpecification | string {
  if (view === "de_facto") return "#4c9a5a";
  return ["case", ["==", ["get", `adm0_a3_${view}`], ["get", "adm0_a3"]], "#4c9a5a", "#c8423b"];
}

export function layerStyles(tiled: string | null, view: string): LayerSpecification[] {
  const src = (layer: string) => (tiled ? { source: tiled, "source-layer": layer } : { source: layer });
  return [
    { id: "marine-fill", type: "fill", ...src("marine"), paint: { "fill-color": "#b5cde4" } },
    { id: "countries-fill", type: "fill", ...src("countries"), paint: { "fill-color": "#f4f1ea" } },
    { id: "lakes-fill", type: "fill", ...src("lakes"), paint: { "fill-color": "#b5cde4" } },
    {
      id: "admin1-line",
      type: "line",
      ...src("admin1"),
      paint: { "line-color": "#a89f91", "line-width": 0.5 },
    },
    {
      id: "countries-line",
      type: "line",
      ...src("countries"),
      paint: { "line-color": "#6b6357", "line-width": 1 },
    },
    {
      id: "worldviews-fill",
      type: "fill",
      ...src("worldviews"),
      paint: { "fill-color": worldviewColor(view), "fill-opacity": 0.6 },
    },
  ] as LayerSpecification[];
}
