// The pointer on a map: the area under it lights up with its name; a click means that area, a
// double-click the exact point. One click handler does both: it waits a moment for a second click.
// Where areas lie on each other the tooltip says how many, and a right-click (a long press on a
// touch screen) lists them all to choose from. While an area is drawn (draw.ts) the clicks are the
// drawing's. Tip.tsx draws the tooltip.

import type * as maplibregl from "maplibre-gl";

import { pickArea, size } from "@placewise/map";
import { store } from "./lib/store";
import type { MapArea, MapView } from "@placewise/map";

const DOUBLE_MS = 260;
const DOUBLE_PX = 14;

export interface Gestures {
  /** the area clicked, and every area there, smallest to largest by the map's pick */
  onArea(area: MapArea, at: maplibregl.LngLat, all: MapArea[]): void;
  /** a point: double-clicked, or clicked where there is no area */
  onPoint(at: maplibregl.LngLat): void;
  /** whether an area is being drawn */
  busy(): boolean;
  /** whether this click was the drawing's last */
  taken(): boolean;
  /** which of the areas under the pointer is meant (smallest first otherwise) */
  choose?(all: MapArea[]): MapArea | undefined;
  /** what the area is, for the tooltip */
  kind(area: MapArea): string;
  /** a right-click: every area under the pointer, smallest first, the one a click opens, and where
   * on the page */
  onMenu(all: MapArea[], picked: MapArea | undefined, at: maplibregl.LngLat, page: { x: number; y: number }): void;
}

/** The tooltip: the area under the pointer, what it is, how many more lie there, and the pointer on
 * the page (x, y); `area` null hides it. */
export const tipState = store<{ area: { name: string; kind: string; more: number } | null; x: number; y: number }>({
  area: null,
  x: 0,
  y: 0,
});

/** The areas under the pointer, smallest first. */
export const smallestFirst = (all: MapArea[]): MapArea[] => [...all].sort((a, b) => size(a.box) - size(b.box));

export function setupGestures(view: MapView, on: Gestures) {
  const { map } = view;
  const pick = (all: MapArea[]) => on.choose?.(all) ?? pickArea(all, map.getZoom());
  let first: { x: number; y: number; timer: ReturnType<typeof setTimeout> } | null = null;

  map.on("click", (event) => {
    if (on.taken() || on.busy()) {
      if (first) clearTimeout(first.timer);
      first = null;
      return;
    }
    const { x, y } = event.point;
    if (first && Math.hypot(first.x - x, first.y - y) <= DOUBLE_PX) {
      clearTimeout(first.timer);
      first = null;
      on.onPoint(event.lngLat.wrap());
      return;
    }
    if (first) clearTimeout(first.timer);
    const all = view.areasAt(event.point);
    const area = pick(all);
    first = {
      x,
      y,
      timer: setTimeout(() => {
        first = null;
        if (area) on.onArea(area, event.lngLat.wrap(), all);
        else on.onPoint(event.lngLat.wrap());
      }, DOUBLE_MS),
    };
  });

  map.on("contextmenu", (event) => {
    if (on.busy()) return;
    const all = smallestFirst(view.areasAt(event.point));
    if (!all.length) return;
    event.preventDefault();
    if (first) clearTimeout(first.timer);
    first = null;
    leave();
    const box = map.getContainer().getBoundingClientRect();
    on.onMenu(all, pick(all), event.lngLat.wrap(), { x: box.left + event.point.x, y: box.top + event.point.y });
  });

  let frame = 0;
  const leave = () => {
    cancelAnimationFrame(frame);
    frame = 0;
    view.hover(null);
    if (tipState.get().area) tipState.set({ area: null });
  };
  map.on("mousemove", (event) => {
    if ((event.originalEvent as { pointerType?: string }).pointerType === "touch") return;
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (on.busy() || map.isMoving()) {
        leave();
        return;
      }
      const all = view.areasAt(event.point);
      const area = pick(all) ?? null;
      view.hover(area);
      map.getCanvas().style.cursor = area ? "pointer" : "";
      if (!area) {
        if (tipState.get().area) tipState.set({ area: null });
        return;
      }
      const box = map.getContainer().getBoundingClientRect();
      tipState.set({
        area: { name: area.name, kind: on.kind(area), more: all.length - 1 },
        x: box.left + event.point.x,
        y: box.top + event.point.y,
      });
    });
  });
  map.on("mouseout", leave);
  map.on("movestart", leave);
}
