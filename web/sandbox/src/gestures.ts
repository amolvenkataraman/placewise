// The pointer on a map: the area under it lights up with its name; a click means that area, a
// double-click the exact point. One click handler does both: it waits a moment for a second click.
// While an area is drawn (draw.ts) the clicks are the drawing's.

import type * as maplibregl from "maplibre-gl";

import { pickArea } from "@placewise/map";
import { escapeHtml } from "./markdown";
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
}

export function setupGestures(view: MapView, tip: HTMLElement, on: Gestures) {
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

  let frame = 0;
  const leave = () => {
    cancelAnimationFrame(frame);
    frame = 0;
    view.hover(null);
    tip.hidden = true;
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
      const area = pick(view.areasAt(event.point)) ?? null;
      view.hover(area);
      map.getCanvas().style.cursor = area ? "pointer" : "";
      tip.hidden = !area;
      if (!area) return;
      tip.innerHTML = `<strong>${escapeHtml(area.name)}</strong> <span>${escapeHtml(on.kind(area))}</span>`;
      const box = map.getContainer().getBoundingClientRect();
      const x = box.left + event.point.x;
      const right = x + 16 + tip.offsetWidth > innerWidth - 8;
      tip.style.transform = `translate(${right ? x - 12 - tip.offsetWidth : x + 16}px, ${Math.min(innerHeight - 40, box.top + event.point.y + 16)}px)`;
    });
  });
  map.on("mouseout", leave);
  map.on("movestart", leave);
}
