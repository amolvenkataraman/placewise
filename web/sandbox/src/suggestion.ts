// A found place as the search box lists it, and where choosing it goes.
import type { Entity } from "placewise";

import { placeBox, width } from "@placewise/map/geo"; // a subpath Node can read: this file runs in the tests

export interface Pick {
  name: string;
  id: string;
  lat: number;
  lon: number;
  /** the zoom that shows the place whole */
  z: number;
}

/** The zoom at which a place of radius `km` fills about a third of the map. */
export function zoomFor(km: number | undefined): number {
  if (!km || km <= 0) return 12;
  return Math.max(3, Math.min(14, Math.log2(40_075 / (km * 6))));
}

interface Found {
  id: string;
  name: string;
  kind: string;
  point?: { lat: number; lon: number };
  bbox?: unknown;
  codes?: { iso2?: string };
  name_en?: string;
}
const KINDS: Record<string, string> = {
  country: "Country", admin1: "State or province", admin2: "County or district", locality: "City or town", postal: "Postcode",
  airport: "Airport", park: "Park", water: "Water", notable: "Notable place",
};

/** A found entity as the list shows it, and where choosing it goes; null when it has no point. */
export function suggestion(e: Entity): (Pick & { about: string }) | null {
  const p = e.place as Found | undefined;
  if (!p?.point) return null;
  const box = placeBox(p.bbox);
  const km = box ? (Math.max(box[2] - box[0], width(box) * Math.cos((p.point.lat * Math.PI) / 180)) * 111) / 2 : undefined;
  let country = "";
  if (p.codes?.iso2 && p.kind !== "country") {
    try {
      country = new Intl.DisplayNames(["en"], { type: "region" }).of(p.codes.iso2) ?? "";
    } catch {
      country = p.codes.iso2;
    }
  }
  const english = p.name_en && p.name_en !== p.name ? p.name_en : "";
  const about = [english, KINDS[p.kind] ?? p.kind, country].filter(Boolean).join(" · ");
  return { name: p.name, id: p.id, lat: p.point.lat, lon: p.point.lon, z: zoomFor(km), about };
}
