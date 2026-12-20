// The tiles the page keeps once the engine has made them, so a tile seen before is drawn again
// without asking the engine. Two tiers, each dropping the tile used longest ago: the world's
// (zoom `lowZoom` and below: few tiles, the ones every trip back out needs) and the rest. A city's
// tiles fill only their own tier, so zooming in and back out finds the world as it was left.
//
// Label tiles are kept too. What a label tile says depends on the open packs (a names pack that
// joins names it in another language), so the page drops them when the packs change.

export interface TileCacheOptions {
  /** the highest zoom of the world's tier */
  lowZoom: number;
  /** bytes the world's tier keeps */
  lowBytes: number;
  /** bytes the other tier keeps */
  bytes: number;
}

class Tier {
  readonly tiles = new Map<string, ArrayBuffer>(); // oldest first
  bytes = 0;
  readonly limit: number;
  constructor(limit: number) {
    this.limit = limit;
  }

  get(key: string): ArrayBuffer | undefined {
    const tile = this.tiles.get(key);
    if (tile) {
      this.tiles.delete(key);
      this.tiles.set(key, tile);
    }
    return tile;
  }

  put(key: string, tile: ArrayBuffer) {
    if (tile.byteLength > this.limit) return;
    this.delete(key);
    this.tiles.set(key, tile);
    this.bytes += tile.byteLength;
    for (const [old, kept] of this.tiles) {
      if (this.bytes <= this.limit) break;
      this.tiles.delete(old);
      this.bytes -= kept.byteLength;
    }
  }

  delete(key: string) {
    const had = this.tiles.get(key);
    if (!had) return;
    this.tiles.delete(key);
    this.bytes -= had.byteLength;
  }
}

export class TileCache {
  private readonly low: Tier;
  private readonly high: Tier;
  private readonly lowZoom: number;

  constructor(options: TileCacheOptions) {
    this.low = new Tier(options.lowBytes);
    this.high = new Tier(options.bytes);
    this.lowZoom = options.lowZoom;
  }

  get bytes(): number {
    return this.low.bytes + this.high.bytes;
  }

  /** What each tier holds: tiles and bytes. */
  get tiers() {
    return { low: { tiles: this.low.tiles.size, bytes: this.low.bytes }, high: { tiles: this.high.tiles.size, bytes: this.high.bytes } };
  }

  /** A copy of the tile kept for `key` (MapLibre keeps the buffer it is given), if there is one. */
  get(key: string): ArrayBuffer | undefined {
    return (this.low.get(key) ?? this.high.get(key))?.slice(0);
  }

  /** Keeps a copy of a tile of zoom `z`. */
  put(key: string, z: number, tile: ArrayBuffer) {
    (z <= this.lowZoom ? this.low : this.high).put(key, tile.slice(0));
  }

  /** Drops the tiles whose keys `which` picks. */
  drop(which: (key: string) => boolean) {
    for (const tier of [this.low, this.high]) {
      for (const key of [...tier.tiles.keys()]) if (which(key)) tier.delete(key);
    }
  }
}
