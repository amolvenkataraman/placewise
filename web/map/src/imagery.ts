// Aerial and satellite imagery under the map, to check placewise's outlines against the ground. Off
// unless asked for: the tiles come from the provider over the internet, so the provider sees the
// part of the map being looked at. Each source here may be shown in a free, open-source tool under
// its terms (checked 2026-12-20), with the credit it requires:
//
// - Sentinel-2 cloudless 2016 (EOX): CC BY 4.0, the whole world at about 10 m. EOX's later years
//   are CC BY-NC-SA (not for commercial use), so they are not offered.
// - USGS National Map imagery: public domain, the United States at 1 m. Outside the US its tiles
//   are white, so it is a choice of its own, bounded to the US, not laid over another.
// - swisstopo SWISSIMAGE: free of charge without registration (federal geodata terms), Switzerland
//   at 10 cm.
// - IGN BD ORTHO: Licence Ouverte (Etalab 2.0), France at 20 cm.
// - MapTiler Satellite and Esri World Imagery: with the user's own key, which stays in their
//   browser. Keyless Esri tiles are not licensed for use outside Esri's software.
//
// Apple's imagery can't be used: MapKit JS has no tiles for another renderer. Google's Map Tiles API
// could be, with a session per key; it is not here yet.

export interface ImagerySource {
  id: string;
  title: string;
  /** where it is sharp, and how sharp */
  note: string;
  /** tile URL template; `{key}` stands for the user's key */
  tiles: string;
  tileSize: 256 | 512;
  maxzoom: number;
  /** west, south, east, north: no tile is asked for outside */
  bounds?: [number, number, number, number];
  attribution: string;
  /** the provider whose key it needs, if any */
  needsKey?: "maptiler" | "esri";
}

export const IMAGERY: ImagerySource[] = [
  {
    id: "s2-2016",
    title: "Sentinel-2 cloudless 2016",
    note: "the world, about 10 m: countries, cities, large parks and lakes",
    tiles: "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg",
    tileSize: 256,
    maxzoom: 14,
    attribution:
      '<a href="https://s2maps.eu" target="_blank" rel="noopener">Sentinel-2 cloudless - https://s2maps.eu</a> by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2016 &amp; 2017), CC BY 4.0',
  },
  {
    id: "usgs",
    title: "USGS National Map",
    note: "the United States, 1 m; white outside it",
    tiles: "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}",
    tileSize: 256,
    maxzoom: 16,
    bounds: [-179.2, 17.6, -64.5, 71.5],
    attribution: '<a href="https://www.usgs.gov/programs/national-geospatial-program/national-map" target="_blank" rel="noopener">USGS The National Map: Orthoimagery</a>',
  },
  {
    id: "swisstopo",
    title: "swisstopo SWISSIMAGE",
    note: "Switzerland, 10 cm",
    tiles: "https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.swissimage/default/current/3857/{z}/{x}/{y}.jpeg",
    tileSize: 256,
    maxzoom: 19,
    bounds: [5.9, 45.8, 10.5, 47.9],
    attribution: '<a href="https://www.swisstopo.admin.ch" target="_blank" rel="noopener">© Data: swisstopo</a>',
  },
  {
    id: "ign",
    title: "IGN BD ORTHO",
    note: "France, 20 cm",
    tiles:
      "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=ORTHOIMAGERY.ORTHOPHOTOS&STYLE=normal&TILEMATRIXSET=PM&FORMAT=image/jpeg&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}",
    tileSize: 256,
    maxzoom: 19,
    bounds: [-5.3, 41.3, 9.7, 51.2],
    attribution: '<a href="https://geoservices.ign.fr" target="_blank" rel="noopener">© IGN</a>, Licence Ouverte 2.0',
  },
  {
    id: "maptiler",
    title: "MapTiler Satellite",
    note: "the world, 5 cm to 2 m; your MapTiler key (its free plan is for non-commercial use)",
    tiles: "https://api.maptiler.com/tiles/satellite-v2/{z}/{x}/{y}.jpg?key={key}",
    tileSize: 512,
    maxzoom: 20,
    attribution: '<a href="https://www.maptiler.com/copyright/" target="_blank" rel="noopener">© MapTiler</a> <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>',
    needsKey: "maptiler",
  },
  {
    id: "esri",
    title: "Esri World Imagery",
    note: "the world, 0.3 to 1 m in most places; your ArcGIS Location Platform key",
    tiles: "https://static-map-tiles-api.arcgis.com/arcgis/rest/services/static-basemap-tiles-service/v1/arcgis/imagery/static/tile/{z}/{y}/{x}?token={key}",
    tileSize: 256,
    maxzoom: 19,
    attribution: "Powered by Esri | Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community",
    needsKey: "esri",
  },
];

export const imagerySource = (id: string): ImagerySource | undefined => IMAGERY.find((s) => s.id === id);

/** The tile URL of `source` with `key` in it; null when it needs a key and has none. */
export function imageryTiles(source: ImagerySource, key = ""): string | null {
  if (source.needsKey && !key.trim()) return null;
  return source.tiles.replace("{key}", encodeURIComponent(key.trim()));
}
