// Two worldviews side by side: a second map over the first, cut at a divider that is dragged or moved
// with the arrow keys. The maps move together; each has its own worldview.

import type { MapView } from "@placewise/map";

export interface Compare {
  readonly on: boolean;
  /** the second map while it is shown */
  readonly side: MapView | null;
  start(view: string): Promise<void>;
  stop(): void;
}

export function setupCompare(
  main: MapView,
  host: HTMLElement,
  divider: HTMLElement,
  create: (container: HTMLElement, view: string) => MapView,
): Compare {
  let side: MapView | null = null;
  let at = 50; // the divider, in percent of the map's width
  let following = false;

  const place = (percent: number) => {
    at = Math.max(5, Math.min(95, percent));
    host.style.clipPath = `inset(0 0 0 ${at}%)`;
    divider.style.left = `${at}%`;
    divider.setAttribute("aria-valuenow", String(Math.round(at)));
  };
  const follow = (from: MapView, to: MapView) => () => {
    if (following) return;
    following = true;
    to.map.jumpTo({ center: from.map.getCenter(), zoom: from.map.getZoom(), bearing: from.map.getBearing(), pitch: from.map.getPitch() });
    following = false;
  };
  let followSide: (() => void) | null = null;

  divider.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    divider.setPointerCapture(event.pointerId);
    divider.focus();
    const move = (e: PointerEvent) => {
      const box = host.getBoundingClientRect();
      place(((e.clientX - box.left) / box.width) * 100);
    };
    const up = () => {
      divider.removeEventListener("pointermove", move);
      divider.removeEventListener("pointerup", up);
      divider.removeEventListener("pointercancel", up);
    };
    divider.addEventListener("pointermove", move);
    divider.addEventListener("pointerup", up);
    divider.addEventListener("pointercancel", up);
  });
  divider.addEventListener("keydown", (event) => {
    const step = event.shiftKey ? 10 : 2;
    const to = { ArrowLeft: at - step, ArrowRight: at + step, Home: 5, End: 95 }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    place(to);
  });

  return {
    get on() {
      return side !== null;
    },
    get side() {
      return side;
    },
    async start(view) {
      if (side) {
        side.setView(view);
        return;
      }
      host.hidden = divider.hidden = false;
      document.body.classList.add("comparing");
      place(at);
      const made = create(host, view);
      side = made;
      await made.ready;
      if (side !== made) return;
      made.setLayers(main.layers);
      followSide = follow(main, made);
      main.map.on("move", followSide);
      made.map.on("move", follow(made, main));
      followSide();
    },
    stop() {
      if (followSide) main.map.off("move", followSide);
      followSide = null;
      side?.map.remove();
      side = null;
      host.hidden = divider.hidden = true;
      document.body.classList.remove("comparing");
    },
  };
}
