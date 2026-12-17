// Drawing an area on the map for an area lookup (#12, docs/area-lookup.md): a box (press and drag)
// or a polygon (click each vertex; double-click, Enter or a click on the first vertex closes it;
// Backspace takes the last one back; Escape stops). The area stays drawn while it is inspected.
//
// Longitudes are the map's (beyond ±180 on its world copies): a box is wrapped into -180..180 (west
// > east: across the antimeridian, which the engine takes); a polygon is moved by whole turns so
// its first vertex is in range, and one still beyond ±180 crosses the antimeridian, which polygons
// can't (draw a box there, or two polygons).

import type * as maplibregl from "maplibre-gl";

export type Box = [number, number, number, number];
export type Drawn = { kind: "box"; box: Box } | { kind: "polygon"; ring: number[][] };
export type Mode = "box" | "polygon";

const SOURCE = "area-draw";
const COLOR = "#c2410c";

/** A longitude into [-180, 180). */
export function wrap(lon: number): number {
  return ((((lon + 180) % 360) + 360) % 360) - 180;
}

/** The box two map corners span (any order), wrapped: west > east when it crosses the antimeridian. */
export function boxOf(a: [number, number], b: [number, number]): Box {
  const [lon1, lat1] = a;
  const [lon2, lat2] = b;
  const south = Math.max(-90, Math.min(lat1, lat2));
  const north = Math.min(90, Math.max(lat1, lat2));
  const left = Math.min(lon1, lon2);
  const right = Math.max(lon1, lon2);
  if (right - left >= 360) return [south, -180, north, 180];
  const west = wrap(left);
  let east = wrap(right);
  if (east === -180 && right > left) east = 180;
  return [south, west, north, east];
}

/** A polygon's ring of map [lon, lat] moved into range, or null when it crosses the antimeridian. */
export function ringOf(points: [number, number][]): number[][] | null {
  if (!points.length) return null;
  const shift = wrap(points[0][0]) - points[0][0];
  const ring = points.map(([x, y]) => [x + shift, Math.max(-90, Math.min(90, y))]);
  return ring.every(([x]) => x >= -180 && x <= 180) ? ring : null;
}

type Feature = { type: "Feature"; properties: Record<string, unknown>; geometry: { type: string; coordinates: unknown } };

/** The GeoJSON outline of an area, drawn where the map shows it. */
function outline(drawn: Drawn | null, preview: [number, number][] = []): { type: "FeatureCollection"; features: Feature[] } {
  const features: Feature[] = [];
  if (drawn?.kind === "box") {
    const [s, w, n, e] = drawn.box;
    const east = w > e ? e + 360 : e;
    features.push({
      type: "Feature",
      properties: {},
      geometry: { type: "Polygon", coordinates: [[[w, s], [east, s], [east, n], [w, n], [w, s]]] },
    });
  } else if (drawn?.kind === "polygon") {
    features.push({ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[...drawn.ring, drawn.ring[0]]] } });
  }
  if (preview.length) {
    features.push({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: preview } });
    for (const p of preview) features.push({ type: "Feature", properties: { vertex: true }, geometry: { type: "Point", coordinates: p } });
  }
  return { type: "FeatureCollection", features };
}

export interface DrawTool {
  /** Start drawing; `done` gets the area (null: cancelled). */
  start(mode: Mode, done: (drawn: Drawn | null) => void): void;
  /** Stop drawing, keeping what is shown. */
  stop(): void;
  /** Show an area (or none). */
  show(drawn: Drawn | null): void;
  readonly mode: Mode | null;
  /** Whether this click is the one a box's mouseup makes (then it inspects nothing); once. */
  takeClick(): boolean;
}

export function setupDraw(map: maplibregl.Map): DrawTool {
  map.addSource(SOURCE, { type: "geojson", data: outline(null) as never });
  map.addLayer({ id: "area-fill", type: "fill", source: SOURCE, filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": COLOR, "fill-opacity": 0.12 } });
  map.addLayer({ id: "area-line", type: "line", source: SOURCE, paint: { "line-color": COLOR, "line-width": 2, "line-dasharray": [2, 1] } });
  map.addLayer({ id: "area-vertex", type: "circle", source: SOURCE, filter: ["==", ["get", "vertex"], true], paint: { "circle-radius": 4, "circle-color": COLOR } });
  const setData = (data: ReturnType<typeof outline>) => (map.getSource(SOURCE) as maplibregl.GeoJSONSource).setData(data as never);

  let mode: Mode | null = null;
  let done: ((drawn: Drawn | null) => void) | null = null;
  let corner: [number, number] | null = null;
  let points: [number, number][] = [];
  let swallow = false; // a box just ended: the click its mouseup makes is the drawing's
  map.on("mousedown", () => {
    swallow = false;
  });
  const canvas = map.getCanvasContainer();

  const finish = (drawn: Drawn | null) => {
    const callback = done;
    tool.stop();
    setData(outline(drawn));
    callback?.(drawn);
  };
  const closePolygon = () => {
    if (points.length < 3) return;
    const ring = ringOf(points);
    finish(ring ? { kind: "polygon", ring } : null);
  };
  const lngLat = (e: maplibregl.MapMouseEvent): [number, number] => [e.lngLat.lng, e.lngLat.lat];

  const onDown = (e: maplibregl.MapMouseEvent) => {
    if (mode !== "box") return;
    e.preventDefault();
    corner = lngLat(e);
  };
  const onMove = (e: maplibregl.MapMouseEvent) => {
    if (mode === "box" && corner) {
      const box = boxOf(corner, lngLat(e));
      setData(outline({ kind: "box", box }));
    } else if (mode === "polygon" && points.length) {
      setData(outline(null, [...points, lngLat(e)]));
    }
  };
  const onUp = (e: maplibregl.MapMouseEvent) => {
    if (mode !== "box" || !corner) return;
    const box = boxOf(corner, lngLat(e));
    corner = null;
    swallow = true;
    finish({ kind: "box", box });
  };
  const onClick = (e: maplibregl.MapMouseEvent) => {
    if (mode !== "polygon") return;
    const p = lngLat(e);
    if (points.length >= 3) {
      const first = map.project(points[0] as [number, number]);
      if (Math.hypot(first.x - e.point.x, first.y - e.point.y) < 8) {
        closePolygon();
        return;
      }
    }
    points.push(p);
    setData(outline(null, points));
  };
  const onDouble = (e: maplibregl.MapMouseEvent) => {
    if (mode !== "polygon") return;
    e.preventDefault();
    // the double-click's two clicks added the same vertex twice
    while (points.length > 1 && points[points.length - 1][0] === points[points.length - 2][0] && points[points.length - 1][1] === points[points.length - 2][1]) points.pop();
    closePolygon();
  };
  const onKey = (e: KeyboardEvent) => {
    if (!mode) return;
    if (e.key === "Escape") finish(null);
    else if (e.key === "Enter" && mode === "polygon") closePolygon();
    else if (e.key === "Backspace" && mode === "polygon" && points.length) {
      points.pop();
      setData(outline(null, points));
    } else return;
    e.preventDefault();
  };

  const tool: DrawTool = {
    get mode() {
      return mode;
    },
    takeClick() {
      const taken = swallow;
      swallow = false;
      return taken;
    },
    start(next, callback) {
      tool.stop();
      mode = next;
      done = callback;
      points = [];
      corner = null;
      setData(outline(null));
      map.dragPan.disable();
      map.doubleClickZoom.disable();
      map.boxZoom.disable();
      canvas.classList.add("drawing");
      map.on("mousedown", onDown);
      map.on("mousemove", onMove);
      map.on("mouseup", onUp);
      map.on("click", onClick);
      map.on("dblclick", onDouble);
      document.addEventListener("keydown", onKey);
    },
    stop() {
      if (!mode) return;
      mode = null;
      done = null;
      map.dragPan.enable();
      map.doubleClickZoom.enable();
      map.boxZoom.enable();
      canvas.classList.remove("drawing");
      map.off("mousedown", onDown);
      map.off("mousemove", onMove);
      map.off("mouseup", onUp);
      map.off("click", onClick);
      map.off("dblclick", onDouble);
      document.removeEventListener("keydown", onKey);
    },
    show(drawn) {
      setData(outline(drawn));
    },
  };
  return tool;
}
