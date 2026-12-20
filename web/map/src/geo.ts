// Boxes on the map: south, west, north, east, west > east across the antimeridian.

export type Box = [number, number, number, number];

/** The box a tile's area carries in `bbox` (tiles.rs), or null. */
export function parseBox(text: unknown): Box | null {
  const box = typeof text === "string" ? text.split(",").map(Number) : [];
  return box.length === 4 && box.every(Number.isFinite) ? (box as Box) : null;
}

/** A Place's bbox, as a lookup gives it. */
export function placeBox(bbox: unknown): Box | null {
  const b = bbox as { south: number; west: number; north: number; east: number } | null | undefined;
  const box = b ? [b.south, b.west, b.north, b.east] : [];
  return box.length === 4 && box.every(Number.isFinite) ? (box as Box) : null;
}

export const width = (b: Box) => (b[3] >= b[1] ? b[3] - b[1] : b[3] - b[1] + 360);

/** Roughly its area, to rank areas by: degrees square, narrowed towards the poles. */
export function size(b: Box): number {
  return (b[2] - b[0]) * width(b) * Math.cos((((b[0] + b[2]) / 2) * Math.PI) / 180);
}

const mercator = (lat: number) => {
  const r = (Math.max(-85, Math.min(85, lat)) * Math.PI) / 180;
  return Math.log(Math.tan(Math.PI / 4 + r / 2)) / (2 * Math.PI);
};

/** Its width and height on the map at `zoom`, in pixels. */
export function pixels(b: Box, zoom: number): [number, number] {
  const world = 512 * 2 ** zoom;
  return [(width(b) / 360) * world, (mercator(b[2]) - mercator(b[0])) * world];
}

/** Which of the areas under the pointer a click means: the smallest that can be seen as an area at
 * this zoom (so a click on France from afar is France, not a district a few pixels wide), else
 * the largest there is. */
export function pickArea<T extends { box: Box }>(areas: T[], zoom: number, least = 26): T | undefined {
  const sorted = [...areas].sort((a, b) => size(a.box) - size(b.box));
  return sorted.find((a) => Math.max(...pixels(a.box, zoom)) >= least) ?? sorted[sorted.length - 1];
}
