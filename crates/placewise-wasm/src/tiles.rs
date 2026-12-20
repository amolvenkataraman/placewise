//! Vector tiles of a session's packs, made in the page (docs/sandbox.md, "How it works"): every
//! polygon and point layer as Mapbox Vector Tiles, and a label layer named in the languages and
//! under the worldview asked for, so the Sandbox switches either without refetching geometry.
//!
//! - **Geometry** ([`TileOptions::geometry`]). A polygon layer is read from its overview geometry
//!   (docs/pack-format.md, "Overview geometry") at the zooms a band covers, and from its full
//!   geometry above them, only the features whose box meets the tile, their vertices read by
//!   range (one request per run of nearby rows: rows are in Hilbert order). A layer without
//!   overviews starts at the zoom where a tile holds a bounded number of vertices on average
//!   ([`Drawable::minzoom`]). A point layer gives at most [`POINTS_PER_TILE`] points per tile,
//!   the most important first (population, fame, sitelinks, area, else the pack's rank).
//! - **Duplicates.** Two packs with the same layer of the same features (`world` and
//!   `world-admin`: countries, admin-1, disputed areas) are drawn once, as the first pack's layer:
//!   from the pack with overviews where they cover the zoom, else from the first pack.
//! - **Worldviews.** A feature the worldview tables decide carries `differ`, the views (`|CN|IN|`)
//!   that give it another country or admin-1 than de facto, and `disputed` when flagged, so a
//!   worldview switch is a paint change.
//! - **Boxes.** An area carries `bbox` (`south,west,north,east`), the box to show it whole in: a
//!   tile holds only a part of it. Parts far from the rest are left out ([`main_box`]).
//! - **Labels** ([`TileOptions::labels`]): a `labels` layer of points, each a feature's name as a
//!   lookup names it (the names tables in the languages asked for, then the worldview tables'
//!   names under the view), at the feature's internal point, else the centre of its largest ring.
//!
//! Layers are named by their key, `<pack>/<layer>`.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::{Arc, Mutex, OnceLock};

use placewise_engine::catalog::LayerId;
use placewise_engine::consts::COUNTRIES;
use placewise_engine::naming::Make;
use placewise_engine::results::name_view;
use placewise_engine::results::places::{Areas, Facts, PlaceRef};
use placewise_pack::{Container, ContainerExt, Kind};
use serde_json::{Value as Json, json};

use crate::mvt::{self, Layer, Ring, Value};
use placewise::Session;

/// Tile units across a tile.
pub const EXTENT: u32 = 4096;
/// Tile units drawn beyond each edge, so strokes and labels meet across tiles.
const BUFFER: f64 = 64.0;
/// Points per point layer per tile, the most important first.
pub const POINTS_PER_TILE: usize = 600;
/// Labels per layer per tile.
const LABELS_PER_TILE: usize = 120;
/// Average vertices per tile a layer without overviews may cost at its first zoom.
const VERTICES_PER_TILE: f64 = 250_000.0;
/// Average points per tile at a point layer's first zoom.
const POINTS_AT_MINZOOM: f64 = 4_000.0;
/// Average labels per tile at a layer's first label zoom.
const LABELS_AT_MINZOOM: f64 = 150.0;
/// Rows apart that one read still fetches together (the gap is read and dropped).
const RUN_GAP: u64 = 8_192;
/// The highest zoom tiles are made for.
pub const MAX_ZOOM: u8 = 14;
/// Web Mercator's latitude limit.
const MAX_LAT: f64 = 85.051_128_779_806_59;
/// Properties copied from a layer's columns when it has them.
const PROPERTIES: [&str; 9] = [
    "iso2",
    "adm0_a3",
    "type",
    "tier",
    "class",
    "kind",
    "designation",
    "code",
    "country",
];
/// Fields that rank a layer's features (larger first), in order of preference.
const IMPORTANCE: [&str; 5] = ["population", "fame", "sitelinks", "area_km2", "aland"];

/// What a tile holds.
#[derive(Clone, Debug, Default)]
pub struct TileOptions {
    pub geometry: bool,
    pub labels: bool,
    /// The worldview order the labels are named under (default de_facto).
    pub worldview: Vec<String>,
    /// How labels are named: languages (`local` or BCP-47 tags) and per-region overrides.
    pub languages: Vec<String>,
    pub regions: Vec<(String, Vec<String>)>,
    /// Only these layer keys (None: every layer).
    pub layers: Option<BTreeSet<String>>,
    /// Only the layers drawn under this pack's name (the first pack that has each).
    pub pack: Option<String>,
}

/// One pack's copy of a drawn layer.
#[derive(Clone, Debug)]
struct Source {
    layer: LayerId,
    /// the overview bands' last zooms, ascending (band b covers the zooms up to `bands[b]`)
    bands: Vec<u8>,
    /// this copy's row -> the drawn layer's row (None: the same rows)
    rows: Option<Arc<Vec<usize>>>,
}

/// A layer the tiles draw.
#[derive(Clone, Debug)]
pub struct Drawable {
    /// `<pack>/<layer>` of the first pack that has it
    pub key: String,
    pub name: String,
    pub polygon: bool,
    pub count: usize,
    sources: Vec<Source>,
    /// the first zoom its geometry is drawn at, and its labels
    zooms: OnceLock<(u8, u8)>,
    /// what ranks its features, larger first (None: the pack's order)
    importance: OnceLock<Option<Arc<Vec<f64>>>>,
}

/// Geometry offsets of one layer's band (or full geometry), read whole once.
struct Offsets {
    feature: Vec<i64>,
    part: Vec<i64>,
    ring: Vec<i64>,
    prefix: String,
}

/// Per row: the views that differ from de facto (`|CN|IN|`), and whether it is flagged disputed.
type Differ = Vec<(String, bool)>;

/// What a session's tiles keep between tiles.
#[derive(Default)]
pub struct TileState {
    drawables: OnceLock<Result<Vec<Drawable>, Failure>>,
    offsets: Mutex<BTreeMap<(u32, i8), Arc<Offsets>>>,
    differ: Mutex<BTreeMap<u32, Arc<Differ>>>,
    areas: Areas,
}

/// A failure, as text.
type Failure = String;

fn fail(e: impl core::fmt::Display) -> Failure {
    e.to_string()
}

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(std::sync::PoisonError::into_inner)
}

/// The tile's projection: degrees to tile units.
#[derive(Clone, Copy)]
struct Proj {
    scale: f64,
    x0: f64,
    y0: f64,
}

impl Proj {
    fn new(z: u8, x: u32, y: u32) -> Self {
        let scale = f64::from(1u32 << z) * f64::from(EXTENT);
        Self {
            scale,
            x0: f64::from(x) * f64::from(EXTENT),
            y0: f64::from(y) * f64::from(EXTENT),
        }
    }

    fn xy(&self, lat: f64, lon: f64) -> (f64, f64) {
        let lat = lat.clamp(-MAX_LAT, MAX_LAT);
        let s = libm::sin(lat.to_radians());
        let y = 0.5 - libm::log((1.0 + s) / (1.0 - s)) / (4.0 * core::f64::consts::PI);
        (
            (lon / 360.0 + 0.5) * self.scale - self.x0,
            y * self.scale - self.y0,
        )
    }
}

/// The tile's box in degrees with `margin` tile units around it: (south, west, north, east).
fn tile_box(z: u8, x: u32, y: u32, margin: f64) -> [f64; 4] {
    let n = f64::from(1u32 << z);
    let e = f64::from(EXTENT);
    let lon = |t: f64| t / n * 360.0 - 180.0;
    let lat = |t: f64| {
        let k = core::f64::consts::PI * (1.0 - 2.0 * t / n);
        libm::atan(libm::sinh(k)).to_degrees()
    };
    let (fx, fy) = (f64::from(x), f64::from(y));
    let m = margin / e;
    [lat(fy + 1.0 + m), lon(fx - m), lat(fy - m), lon(fx + 1.0 + m)]
}

/// Whether box `a` (south, west, north, east; west > east across the antimeridian) meets `b`.
fn meets(a: &[f64; 4], b: &[f64; 4]) -> bool {
    if a[2] < b[0] || a[0] > b[2] {
        return false;
    }
    let spans = |s: &[f64; 4]| -> Vec<(f64, f64)> {
        if s[1] <= s[3] {
            vec![(s[1], s[3])]
        } else {
            vec![(s[1], 180.0), (-180.0, s[3])]
        }
    };
    let (sa, sb) = (spans(a), spans(b));
    sa.iter()
        .any(|&(w0, e0)| sb.iter().any(|&(w1, e1)| w0 <= e1 && w1 <= e0))
}

/// The first zoom where all but the busiest 3% of tiles hold at most `per_tile` of the items'
/// weight, each item (lat, lon, weight) counted in the tile its point falls in.
fn first_zoom(items: &[(f64, f64, f64)], per_tile: f64) -> u8 {
    (0..=MAX_ZOOM)
        .find(|&z| {
            let p = Proj::new(z, 0, 0);
            let e = f64::from(EXTENT);
            let mut load: BTreeMap<(i64, i64), f64> = BTreeMap::new();
            for &(la, lo, w) in items {
                let (x, y) = p.xy(la, lo);
                *load.entry(((x / e) as i64, (y / e) as i64)).or_default() += w;
            }
            // the busiest tiles but a few: one dense city or one huge park doesn't hold a world
            // layer back
            let mut loads: Vec<f64> = load.into_values().collect();
            loads.sort_by(f64::total_cmp);
            let at = (loads.len() as f64 * 0.97) as usize;
            loads
                .get(at.min(loads.len().saturating_sub(1)))
                .is_none_or(|&w| w <= per_tile)
        })
        .unwrap_or(MAX_ZOOM)
}

/// The box to show an area in, as tiles carry it (`south,west,north,east`): its largest part's,
/// grown over the parts near it. France without Guiana and Réunion, the United States without
/// Alaska; `parts` are the parts' boxes, none across the antimeridian.
fn main_box(parts: &[[f64; 4]]) -> Option<String> {
    let size = |b: &[f64; 4]| {
        let shrink = libm::cos(((b[0] + b[2]) / 2.0).to_radians());
        (b[2] - b[0]) * (b[3] - b[1]) * shrink
    };
    let gap = |a: &[f64; 4], b: &[f64; 4]| (b[0] - a[2]).max(a[0] - b[2]).max(b[1] - a[3]).max(a[1] - b[3]);
    let mut main = *parts.iter().max_by(|a, b| size(a).total_cmp(&size(b)))?;
    let smallest = size(&main) / 500.0;
    let mut rest: Vec<&[f64; 4]> = parts.iter().filter(|p| size(p) >= smallest).collect();
    loop {
        let reach = (main[2] - main[0]).max(main[3] - main[1]) / 10.0;
        let Some(i) = rest.iter().position(|p| gap(&main, p) <= reach) else {
            break;
        };
        let p = rest.swap_remove(i);
        main = [
            main[0].min(p[0]),
            main[1].min(p[1]),
            main[2].max(p[2]),
            main[3].max(p[3]),
        ];
    }
    Some(main.map(|v| format!("{v:.3}")).join(","))
}

/// The middle of a box (south, west, north, east), across the antimeridian too.
fn centre(b: &[f64; 4]) -> (f64, f64) {
    let lon = if b[1] <= b[3] {
        (b[1] + b[3]) / 2.0
    } else {
        let m = (b[1] + b[3] + 360.0) / 2.0;
        if m > 180.0 { m - 360.0 } else { m }
    };
    ((b[0] + b[2]) / 2.0, lon)
}

/// Clips a ring to the square [lo, hi]² (Sutherland–Hodgman).
fn clip(ring: &[(f64, f64)], lo: f64, hi: f64) -> Vec<(f64, f64)> {
    let mut out: Vec<(f64, f64)> = ring.to_vec();
    for edge in 0..4 {
        if out.is_empty() {
            break;
        }
        let inside = |p: (f64, f64)| match edge {
            0 => p.0 >= lo,
            1 => p.0 <= hi,
            2 => p.1 >= lo,
            _ => p.1 <= hi,
        };
        let cross = |a: (f64, f64), b: (f64, f64)| {
            let (k, t) = match edge {
                0 => (lo, (lo - a.0) / (b.0 - a.0)),
                1 => (hi, (hi - a.0) / (b.0 - a.0)),
                2 => (lo, (lo - a.1) / (b.1 - a.1)),
                _ => (hi, (hi - a.1) / (b.1 - a.1)),
            };
            if edge < 2 {
                (k, a.1 + t * (b.1 - a.1))
            } else {
                (a.0 + t * (b.0 - a.0), k)
            }
        };
        let input = std::mem::take(&mut out);
        let mut prev = *input.last().expect("not empty");
        for &cur in &input {
            match (inside(cur), inside(prev)) {
                (true, true) => out.push(cur),
                (true, false) => {
                    out.push(cross(prev, cur));
                    out.push(cur);
                }
                (false, true) => out.push(cross(prev, cur)),
                (false, false) => {}
            }
            prev = cur;
        }
    }
    out
}

/// A ring in tile units, rounded, with vertices closer than `tolerance` to the last kept one
/// dropped.
fn quantise(ring: &[(f64, f64)], tolerance: f64) -> Ring {
    let mut out: Ring = Vec::with_capacity(ring.len());
    let t2 = tolerance * tolerance;
    for &(x, y) in ring {
        let p = (x.round() as i32, y.round() as i32);
        if let Some(&(lx, ly)) = out.last() {
            let (dx, dy) = (f64::from(p.0 - lx), f64::from(p.1 - ly));
            if p == (lx, ly) || dx * dx + dy * dy < t2 {
                continue;
            }
        }
        out.push(p);
    }
    while out.len() > 1 && out.first() == out.last() {
        out.pop();
    }
    out
}

/// A point well inside a ring: its centroid when that is inside, else the middle of the widest
/// stretch of the ring's horizontal line through the centroid.
fn label_point(ring: &[(f64, f64)]) -> Option<(f64, f64)> {
    let n = ring.len();
    if n < 3 {
        return None;
    }
    let (mut a, mut cx, mut cy) = (0.0, 0.0, 0.0);
    for i in 0..n {
        let (x0, y0) = ring[i];
        let (x1, y1) = ring[(i + 1) % n];
        let f = x0 * y1 - x1 * y0;
        a += f;
        cx += (x0 + x1) * f;
        cy += (y0 + y1) * f;
    }
    if a.abs() < 1e-12 {
        return None;
    }
    let (cx, cy) = (cx / (3.0 * a), cy / (3.0 * a));
    let mut xs: Vec<f64> = Vec::new();
    for i in 0..n {
        let (x0, y0) = ring[i];
        let (x1, y1) = ring[(i + 1) % n];
        if (y0 > cy) != (y1 > cy) {
            xs.push(x0 + (cy - y0) / (y1 - y0) * (x1 - x0));
        }
    }
    xs.sort_by(f64::total_cmp);
    if xs.chunks(2).any(|w| w.len() == 2 && w[0] <= cx && cx <= w[1]) {
        return Some((cx, cy));
    }
    xs.chunks(2)
        .filter(|w| w.len() == 2)
        .max_by(|p, q| (p[1] - p[0]).total_cmp(&(q[1] - q[0])))
        .map(|w| ((w[0] + w[1]) / 2.0, cy))
}

/// The overview bands' last zooms a layer's manifest entry lists, ascending.
fn bands(raw: &Json) -> Vec<u8> {
    let mut out: Vec<u8> = raw["overview"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(|b| b["zmax"].as_u64().map(|z| z.min(u64::from(MAX_ZOOM)) as u8))
        .collect();
    out.sort_unstable();
    out
}

impl TileState {
    /// The layers the tiles draw, in the packs' order (made once).
    pub fn drawables<C: Container>(&self, s: &Session<C>) -> Result<&[Drawable], Failure> {
        self.drawables
            .get_or_init(|| make_drawables(s))
            .as_deref()
            .map_err(Clone::clone)
    }

    /// The drawn layers as JSON: `[{"key", "pack", "layer", "kind", "count", "overview":
    /// [{"pack", "zmax"}], "sources": [pack...], "fields", "minzoom"?, "label_minzoom"?}]`, the
    /// zooms once a tile has worked them out (or `zooms` asks for them now).
    pub fn catalog<C: Container>(&self, s: &Session<C>, zooms: bool) -> Result<Json, Failure> {
        let cat = &s.engine().catalog;
        let out: Vec<Json> = self
            .drawables(s)?
            .iter()
            .map(|d| {
                let first = d.sources[0].layer;
                let fields: Vec<String> = cat
                    .layer(first)
                    .map(|l| l.meta().fields.iter().map(|f| f.name.clone()).collect())
                    .unwrap_or_default();
                let overview: Vec<Json> = d
                    .sources
                    .iter()
                    .filter(|src| !src.bands.is_empty())
                    .map(|src| json!({"pack": cat.pack_name(cat.pack_of(src.layer)), "zmax": src.bands}))
                    .collect();
                let z = if zooms { d.zooms(s).ok() } else { d.zooms.get().copied() };
                let data_sources = cat
                    .layer(first)
                    .map(|l| l.meta().sources.clone())
                    .unwrap_or_default();
                let mut entry = json!({
                    "key": d.key,
                    "data_sources": data_sources,
                    "pack": cat.pack_name(cat.pack_of(first)),
                    "layer": d.name,
                    "kind": if d.polygon { "polygon" } else { "point" },
                    "count": d.count,
                    "overview": overview,
                    "sources": d.sources.iter().map(|src| cat.pack_name(cat.pack_of(src.layer))).collect::<Vec<_>>(),
                    "fields": fields,
                });
                if let Some((minzoom, label_minzoom)) = z {
                    entry["minzoom"] = json!(minzoom);
                    entry["label_minzoom"] = json!(label_minzoom);
                }
                entry
            })
            .collect();
        Ok(Json::Array(out))
    }

    fn offsets<C: Container>(
        &self,
        s: &Session<C>,
        layer: LayerId,
        band: Option<usize>,
    ) -> Result<Arc<Offsets>, Failure> {
        let key = (layer.0, band.map_or(-1, |b| b as i8));
        if let Some(o) = lock(&self.offsets).get(&key) {
            return Ok(o.clone());
        }
        let cat = &s.engine().catalog;
        let c = &cat.packs()[cat.pack_of(layer)];
        let name = cat.name(layer);
        let prefix = match band {
            Some(b) => format!("{name}/overview/{b}/"),
            None => format!("{name}/geom/"),
        };
        let read = |f: &str| -> Result<Vec<i64>, Failure> {
            Ok(c.container()
                .vector::<i64>(&format!("{prefix}{f}"), None)
                .map_err(fail)?
                .into_owned())
        };
        let made = Arc::new(Offsets {
            feature: read("feature")?,
            part: read("part")?,
            ring: read("ring")?,
            prefix,
        });
        if made.feature.len() != cat.count(layer) + 1 {
            return Err(format!(
                "{}: {}feature has {} entries",
                cat.key(layer),
                made.prefix,
                made.feature.len()
            ));
        }
        lock(&self.offsets).insert(key, made.clone());
        Ok(made)
    }

    /// Per drawn row, the views (`|CN|IN|`) whose country or admin-1 for it is not de facto's,
    /// and whether it is flagged disputed; empty without worldview tables.
    fn differ<C: Container>(&self, s: &Session<C>, layer: LayerId) -> Result<Arc<Differ>, Failure> {
        if let Some(d) = lock(&self.differ).get(&layer.0) {
            return Ok(d.clone());
        }
        let cat = &s.engine().catalog;
        let mut out = Vec::new();
        if let Some(w) = s
            .engine()
            .admin
            .worldviews
            .as_ref()
            .filter(|w| !w.tables.is_empty())
        {
            let ids = cat.strs_or_empty(layer, "id").map_err(fail)?;
            out.reserve(cat.count(layer));
            for row in 0..cat.count(layer) {
                let Some(f) = w.tables.feature(placewise_pack::fid(ids.get(row))) else {
                    out.push((String::new(), false));
                    continue;
                };
                let base = f.de_facto.unwrap_or_default();
                let mut views = String::new();
                for (v, said) in &f.views {
                    let country = said.country.is_some() && said.country != base.country;
                    let admin1 = said.admin1.is_some() && said.admin1 != base.admin1;
                    if country || admin1 || said.demote != base.demote {
                        if views.is_empty() {
                            views.push('|');
                        }
                        views.push_str(&w.tables.views[*v as usize]);
                        views.push('|');
                    }
                }
                out.push((views, f.disputed.is_some_and(|(d, _)| d)));
            }
        }
        let made = Arc::new(out);
        lock(&self.differ).insert(layer.0, made.clone());
        Ok(made)
    }

    /// The tile (z, x, y) as MVT bytes.
    pub fn tile<C: Container>(
        &self,
        s: &Session<C>,
        z: u8,
        x: u32,
        y: u32,
        opt: &TileOptions,
    ) -> Result<Vec<u8>, Failure> {
        if z > MAX_ZOOM || x >= 1u32 << z || y >= 1u32 << z {
            return Err(format!("no tile {z}/{x}/{y}"));
        }
        let drawables = self.drawables(s)?;
        let proj = Proj::new(z, x, y);
        let reach = tile_box(z, x, y, BUFFER);
        let inner = tile_box(z, x, y, 0.0);
        let mut layers = Vec::new();
        let mut labels = Layer::new("labels", EXTENT);
        let prefs = if opt.labels {
            Some(placewise_engine::names::Prefs::parse(
                &opt.languages,
                &opt.regions,
            )?)
        } else {
            None
        };
        let mut namer = match &prefs {
            Some(p) => Some(Namer::new(self, s, opt, p)?),
            None => None,
        };
        for d in drawables {
            if opt.layers.as_ref().is_some_and(|keep| !keep.contains(&d.key))
                || opt
                    .pack
                    .as_ref()
                    .is_some_and(|p| d.key.split_once('/').is_none_or(|(k, _)| k != p))
            {
                continue;
            }
            let (minzoom, label_minzoom) = d.zooms(s)?;
            let draw = opt.geometry && z >= minzoom;
            let label = namer.is_some() && z >= label_minzoom;
            if !draw && !label {
                continue;
            }
            let mut out = Layer::new(&d.key, EXTENT);
            if d.polygon {
                self.polygons(
                    s,
                    d,
                    z,
                    &proj,
                    &reach,
                    &inner,
                    draw.then_some(&mut out),
                    label.then_some(()).and(namer.as_mut()),
                    &mut labels,
                )?;
            } else {
                self.points(
                    s,
                    d,
                    &proj,
                    &reach,
                    &inner,
                    draw.then_some(&mut out),
                    label.then_some(()).and(namer.as_mut()),
                    &mut labels,
                )?;
            }
            layers.push(out);
        }
        layers.push(labels);
        s.read_error().map_err(fail)?;
        Ok(mvt::tile(&layers))
    }

    #[allow(clippy::too_many_arguments)]
    fn polygons<C: Container>(
        &self,
        s: &Session<C>,
        d: &Drawable,
        z: u8,
        proj: &Proj,
        reach: &[f64; 4],
        inner: &[f64; 4],
        mut out: Option<&mut Layer>,
        mut namer: Option<&mut Namer<'_, C>>,
        labels: &mut Layer,
    ) -> Result<(), Failure> {
        let cat = &s.engine().catalog;
        // the coarsest band that covers z, else the first pack's full geometry
        let (src, band) = d
            .sources
            .iter()
            .find_map(|src| {
                src.bands
                    .iter()
                    .position(|&zmax| zmax >= z)
                    .map(|b| (src, Some(b)))
            })
            .unwrap_or((&d.sources[0], None));
        let boxes = cat.bboxes(src.layer).map_err(fail)?;
        let mut rows: Vec<usize> = (0..boxes.len()).filter(|&r| meets(&boxes[r], reach)).collect();
        if rows.is_empty() {
            return Ok(());
        }
        let first = d.sources[0].layer;
        let props = self.properties(s, d, first)?;
        let differ = self.differ(s, first)?;
        let offsets = self.offsets(s, src.layer, band)?;
        let verts = Vertices::read(s, src.layer, &offsets, &rows)?;
        let canon = |r: usize| src.rows.as_ref().map_or(r, |m| m[r]);
        // the most important features' labels first
        let importance = d.importance(s)?;
        if let Some(imp) = &importance {
            rows.sort_by(|&a, &b| imp[canon(b)].total_cmp(&imp[canon(a)]).then(a.cmp(&b)));
        }
        let lo = -BUFFER;
        let hi = f64::from(EXTENT) + BUFFER;
        let tolerance = if band.is_some() { 0.0 } else { 2.0 };
        let mut labelled = 0;
        let intpt = d.polygon && cat.has_field(first, "intpt_lat") && cat.has_field(first, "intpt_lon");
        for &r in &rows {
            let row = canon(r);
            let o = &offsets;
            let (p0, p1) = (o.feature[r] as usize, o.feature[r + 1] as usize);
            let mut rings: Vec<(bool, Ring)> = Vec::new();
            let mut largest: Option<(f64, Vec<(f64, f64)>)> = None;
            let mut parts: Vec<[f64; 4]> = Vec::new();
            for p in p0..p1 {
                let (r0, r1) = (o.part[p] as usize, o.part[p + 1] as usize);
                let mut outer_kept = false;
                for ring in r0..r1 {
                    let (v0, v1) = (o.ring[ring] as u64, o.ring[ring + 1] as u64);
                    let pts: Vec<(f64, f64)> = (v0..v1)
                        .map(|v| {
                            let (la, lo_) = verts.get(v);
                            proj.xy(f64::from(la) / 1e7, f64::from(lo_) / 1e7)
                        })
                        .collect();
                    let outer = ring == r0;
                    if outer && out.is_some() {
                        let (mut lo_, mut hi_) = ((i32::MAX, i32::MAX), (i32::MIN, i32::MIN));
                        for (la, lo) in (v0..v1).map(|v| verts.get(v)) {
                            lo_ = (lo_.0.min(la), lo_.1.min(lo));
                            hi_ = (hi_.0.max(la), hi_.1.max(lo));
                        }
                        parts.push([lo_.0, lo_.1, hi_.0, hi_.1].map(|v| f64::from(v) / 1e7));
                    }
                    if outer && namer.is_some() && !intpt {
                        let a = mvt_area(&pts).abs();
                        if largest.as_ref().is_none_or(|(b, _)| a > *b) {
                            largest = Some((a, pts.clone()));
                        }
                    }
                    if out.is_none() {
                        continue;
                    }
                    let (mut x0, mut y0, mut x1, mut y1) = (f64::MAX, f64::MAX, f64::MIN, f64::MIN);
                    for &(x, y) in &pts {
                        x0 = x0.min(x);
                        y0 = y0.min(y);
                        x1 = x1.max(x);
                        y1 = y1.max(y);
                    }
                    if x1 < lo || x0 > hi || y1 < lo || y0 > hi {
                        if outer {
                            outer_kept = false;
                        }
                        continue;
                    }
                    if !outer && !outer_kept {
                        continue;
                    }
                    let clipped = if x0 >= lo && x1 <= hi && y0 >= lo && y1 <= hi {
                        pts
                    } else {
                        clip(&pts, lo, hi)
                    };
                    let q = quantise(&clipped, tolerance);
                    if outer {
                        outer_kept = q.len() >= 3;
                    }
                    rings.push((outer, q));
                }
            }
            if let Some(layer) = out.as_deref_mut() {
                let mut ps = props.of(row);
                if let Some((views, disputed)) = differ.get(row) {
                    if !views.is_empty() {
                        ps.push(("differ", Value::Str(views.clone())));
                    }
                    if *disputed {
                        ps.push(("disputed", Value::Num(1.0)));
                    }
                }
                if let Some(b) = main_box(&parts) {
                    ps.push(("bbox", Value::Str(b)));
                }
                layer.polygon(row as u64, &rings, &ps);
            }
            if let Some(n) = namer.as_deref_mut() {
                if labelled >= LABELS_PER_TILE {
                    continue;
                }
                let at = if intpt {
                    let la = cat.number(first, "intpt_lat", row).map_err(fail)?;
                    let lo_ = cat.number(first, "intpt_lon", row).map_err(fail)?;
                    la.zip(lo_).map(|(a, b)| proj.xy(a, b))
                } else {
                    largest.as_ref().and_then(|(_, ring)| label_point(ring))
                };
                if let Some((lx, ly)) = at {
                    if inside_tile(lx, ly) && meets(&boxes[r], inner) {
                        n.label(labels, d, first, row, (lx, ly), &props)?;
                        labelled += 1;
                    }
                }
            }
        }
        Ok(())
    }

    #[allow(clippy::too_many_arguments)]
    fn points<C: Container>(
        &self,
        s: &Session<C>,
        d: &Drawable,
        proj: &Proj,
        reach: &[f64; 4],
        inner: &[f64; 4],
        mut out: Option<&mut Layer>,
        mut namer: Option<&mut Namer<'_, C>>,
        labels: &mut Layer,
    ) -> Result<(), Failure> {
        let cat = &s.engine().catalog;
        let layer = d.sources[0].layer;
        let c = cat.coords(layer).map_err(fail)?;
        let within = |r: usize, b: &[f64; 4]| {
            let (la, lo) = (c.lat[r], c.lon[r]);
            la >= b[0]
                && la <= b[2]
                && if b[1] <= b[3] {
                    lo >= b[1] && lo <= b[3]
                } else {
                    lo >= b[1] || lo <= b[3]
                }
        };
        let mut rows: Vec<usize> = (0..c.lat.len()).filter(|&r| within(r, reach)).collect();
        let importance = d.importance(s)?;
        match &importance {
            Some(imp) => rows.sort_by(|&a, &b| imp[b].total_cmp(&imp[a]).then(a.cmp(&b))),
            None => {
                if let Some(rank) = &c.rank {
                    rows.sort_by_key(|&r| (rank[r], r));
                }
            }
        }
        rows.truncate(POINTS_PER_TILE);
        let props = self.properties(s, d, layer)?;
        let mut labelled = 0;
        for &r in &rows {
            let (px, py) = proj.xy(c.lat[r], c.lon[r]);
            if let Some(l) = out.as_deref_mut() {
                let ps = props.of(r);
                l.point(r as u64, (px.round() as i32, py.round() as i32), &ps);
            }
            if let Some(n) = namer.as_deref_mut() {
                if labelled < LABELS_PER_TILE && within(r, inner) {
                    n.label(labels, d, layer, r, (px, py), &props)?;
                    labelled += 1;
                }
            }
        }
        Ok(())
    }

    fn properties<C: Container>(
        &self,
        s: &Session<C>,
        d: &Drawable,
        layer: LayerId,
    ) -> Result<Props, Failure> {
        let cat = &s.engine().catalog;
        let meta = cat.layer(layer).map_err(fail)?.meta();
        let mut strs = Vec::new();
        let mut nums = Vec::new();
        for f in ["id", "name"].into_iter().chain(PROPERTIES) {
            match meta.field(f).map(|m| &m.ty) {
                Some(placewise_pack::FieldType::Str) => {
                    strs.push((f, cat.strs_or_empty(layer, f).map_err(fail)?))
                }
                Some(_) => {
                    if let Some(v) = cat.f64s(layer, f).map_err(fail)? {
                        nums.push((f, v));
                    }
                }
                None => {}
            }
        }
        let _ = d;
        Ok(Props { strs, nums })
    }
}

fn inside_tile(x: f64, y: f64) -> bool {
    let e = f64::from(EXTENT);
    (0.0..e).contains(&x) && (0.0..e).contains(&y)
}

fn mvt_area(ring: &[(f64, f64)]) -> f64 {
    let n = ring.len();
    let mut a = 0.0;
    for i in 0..n {
        let (x0, y0) = ring[i];
        let (x1, y1) = ring[(i + 1) % n];
        a += x0 * y1 - x1 * y0;
    }
    a / 2.0
}

/// A layer's copied columns.
struct Props {
    strs: Vec<(&'static str, Arc<placewise_engine::catalog::Strs>)>,
    nums: Vec<(&'static str, Arc<Vec<f64>>)>,
}

impl Props {
    fn of(&self, row: usize) -> Vec<(&'static str, Value)> {
        let mut out = Vec::with_capacity(self.strs.len() + self.nums.len() + 2);
        for (k, v) in &self.strs {
            let t = v.get(row);
            if !t.is_empty() {
                out.push((*k, Value::Str(t.to_string())));
            }
        }
        for (k, v) in &self.nums {
            if v[row].is_finite() {
                out.push((*k, Value::Num(v[row])));
            }
        }
        out
    }
}

/// The vertices of some features of a layer, read in runs of nearby rows.
struct Vertices {
    runs: Vec<(u64, Vec<i32>, Vec<i32>)>,
}

impl Vertices {
    fn read<C: Container>(
        s: &Session<C>,
        layer: LayerId,
        o: &Offsets,
        rows: &[usize],
    ) -> Result<Self, Failure> {
        let cat = &s.engine().catalog;
        let c = cat.packs()[cat.pack_of(layer)].container();
        let span = |r: usize| {
            let (p0, p1) = (o.feature[r] as usize, o.feature[r + 1] as usize);
            (
                o.ring[o.part[p0] as usize] as u64,
                o.ring[o.part[p1] as usize] as u64,
            )
        };
        let mut wanted: Vec<(u64, u64)> = Vec::new();
        for &r in rows {
            let (a, b) = span(r);
            if a == b {
                continue;
            }
            match wanted.last_mut() {
                Some(last) if a <= last.1 + RUN_GAP && a >= last.0 => last.1 = last.1.max(b),
                _ => wanted.push((a, b)),
            }
        }
        let (lat_name, lon_name) = (format!("{}lat", o.prefix), format!("{}lon", o.prefix));
        let whole = !c.framed(&lat_name).map_err(fail)? && !c.framed(&lon_name).map_err(fail)?;
        let mut runs = Vec::with_capacity(wanted.len());
        if whole {
            let lat = c.vector::<i32>(&lat_name, None).map_err(fail)?;
            let lon = c.vector::<i32>(&lon_name, None).map_err(fail)?;
            for (a, b) in wanted {
                runs.push((
                    a,
                    lat[a as usize..b as usize].to_vec(),
                    lon[a as usize..b as usize].to_vec(),
                ));
            }
        } else {
            let axis = |name: &str, a: u64, b: u64| -> Result<Vec<i32>, Failure> {
                match c.array_frames(name, a, b).map_err(fail)? {
                    Some(f) => {
                        let coord = placewise_pack::geometry::Coord::Frames {
                            frames: &f.frames,
                            per: f.per,
                            first: f.first,
                        };
                        Ok((a as usize..b as usize).map(|i| coord.get(i)).collect())
                    }
                    None => Ok(c.vector::<i32>(name, None).map_err(fail)?[a as usize..b as usize].to_vec()),
                }
            };
            for (a, b) in wanted {
                runs.push((a, axis(&lat_name, a, b)?, axis(&lon_name, a, b)?));
            }
        }
        Ok(Self { runs })
    }

    fn get(&self, v: u64) -> (i32, i32) {
        let k = self.runs.partition_point(|(a, _, _)| *a <= v) - 1;
        let (a, lat, lon) = &self.runs[k];
        let i = (v - a) as usize;
        (lat[i], lon[i])
    }
}

/// Names labels as a lookup names places: the names tables in the languages asked for, the
/// worldview tables' names under the view.
struct Namer<'s, C: Container> {
    facts: Facts<'s, C>,
    view: Option<u16>,
    s: &'s Session<C>,
    /// the labels placed in this tile: a name already placed nearby (a city and the district of
    /// the same name) is placed once
    placed: Vec<(String, f64, f64)>,
}

/// How near, in tile units, a label of the same name must be to be left out (an eighth of a tile).
const SAME_LABEL_NEAR: f64 = EXTENT as f64 / 8.0;

impl<'s, C: Container> Namer<'s, C> {
    fn new(
        state: &'s TileState,
        s: &'s Session<C>,
        opt: &TileOptions,
        prefs: &'s placewise_engine::names::Prefs,
    ) -> Result<Self, Failure> {
        let order = s
            .order(&opt.worldview)
            .or_else(|_| s.order(&["de_facto".to_string()]))
            .map_err(fail)?;
        let e = s.engine();
        let views = e.admin.worldviews.as_ref().map(|w| &w.tables);
        let facts = Facts::new(
            &e.catalog,
            &e.tables,
            e.catalog.first(COUNTRIES),
            &e.country_names,
            &state.areas,
        )
        .with_views(views)
        .with_names(&e.names, prefs);
        Ok(Self {
            facts,
            view: views.and_then(|v| name_view(&order, v)),
            s,
            placed: Vec::new(),
        })
    }

    fn label(
        &mut self,
        out: &mut Layer,
        d: &Drawable,
        layer: LayerId,
        row: usize,
        (x, y): (f64, f64),
        props: &Props,
    ) -> Result<(), Failure> {
        let cat = &self.s.engine().catalog;
        let views = self.s.engine().admin.worldviews.as_ref().map(|w| &w.tables);
        let id = cat.strs_or_empty(layer, "id").map_err(fail)?.get(row).to_string();
        // as a lookup: a country takes the view's name only where the view has one of its own
        // (China under TW), and either is said in the languages asked for
        let key = placewise_pack::fid(&id);
        let named = views.filter(|v| !v.names.is_empty()).and_then(|v| {
            if cat.name(layer) == COUNTRIES {
                v.own_name_index(key, self.view?)
            } else {
                v.name_index(key, self.view)
            }
        });
        let mut place = PlaceRef::own(layer, row);
        if let Some(k) = named {
            place.make = Make::Named(k as u32);
        }
        let name = self.facts.name(place).map_err(fail)?.to_string();
        if name.is_empty() {
            return Ok(());
        }
        let near = |&(ref n, px, py): &(String, f64, f64)| {
            *n == name && (px - x).abs() < SAME_LABEL_NEAR && (py - y).abs() < SAME_LABEL_NEAR
        };
        if self.placed.iter().any(near) {
            return Ok(());
        }
        self.placed.push((name.clone(), x, y));
        let rank = d.importance(self.s)?.as_ref().map_or(0.0, |imp| imp[row]);
        let mut ps = vec![
            ("name", Value::Str(name)),
            ("layer", Value::Str(d.key.clone())),
            ("kind", Value::Str(d.name.clone())),
            ("rank", Value::Num(if rank.is_finite() { rank } else { 0.0 })),
        ];
        ps.extend(
            props
                .of(row)
                .into_iter()
                .filter(|(k, _)| *k == "id" || *k == "tier" || *k == "type"),
        );
        out.point(row as u64, (x.round() as i32, y.round() as i32), &ps);
        Ok(())
    }
}

/// The drawn layers of a session's packs (see the module's documentation).
fn make_drawables<C: Container>(s: &Session<C>) -> Result<Vec<Drawable>, Failure> {
    let cat = &s.engine().catalog;
    let mut out: Vec<Drawable> = Vec::new();
    for layer in cat.layers() {
        let polygon = match cat.kind(layer) {
            Kind::Polygon => true,
            Kind::Point => false,
            _ => continue,
        };
        let count = cat.count(layer);
        if count == 0 {
            continue;
        }
        let pack = &cat.packs()[cat.pack_of(layer)];
        let name = cat.name(layer).to_string();
        let raw = pack
            .layers()
            .iter()
            .find(|m| m.name == name)
            .map(|m| m.raw.clone())
            .unwrap_or(Json::Null);
        let src_bands = if polygon { bands(&raw) } else { Vec::new() };
        // the same features in another pack: drawn once
        if let Some(d) = out
            .iter_mut()
            .find(|d| d.name == name && d.count == count && d.polygon == polygon)
        {
            let first = d.sources[0].layer;
            let mine = cat.strs_or_empty(layer, "id").map_err(fail)?;
            let theirs = cat.strs_or_empty(first, "id").map_err(fail)?;
            let rows: Option<Vec<usize>> = if (0..count).all(|r| mine.get(r) == theirs.get(r)) {
                None
            } else {
                let at: BTreeMap<&str, usize> = (0..count).map(|r| (theirs.get(r), r)).collect();
                let mapped: Option<Vec<usize>> = (0..count).map(|r| at.get(mine.get(r)).copied()).collect();
                match mapped {
                    Some(m) => Some(m),
                    None => {
                        // other features after all: a layer of its own
                        None.or(Some(Vec::new()))
                    }
                }
            };
            if rows.as_ref().is_none_or(|m| !m.is_empty()) {
                d.sources.push(Source {
                    layer,
                    bands: src_bands.clone(),
                    rows: rows.map(Arc::new),
                });
                continue;
            }
        }
        out.push(Drawable {
            key: cat.key(layer).to_string(),
            name,
            polygon,
            count,
            sources: vec![Source {
                layer,
                bands: src_bands,
                rows: None,
            }],
            zooms: OnceLock::new(),
            importance: OnceLock::new(),
        });
    }
    Ok(out)
}

/// Every name of row `row` of layer `key` (`<pack>/<layer>`, as a Result's places give it), with
/// its language tag, kind and source, and the name `languages` resolve to: `{"name", "name_en",
/// "names": [{"text", "tag", "kind", "source"}]}` (location pack first, display names first), or
/// null when the layer has no names tables.
pub fn place_names<C: Container>(
    s: &Session<C>,
    key: &str,
    row: usize,
    languages: &[String],
) -> Result<Json, Failure> {
    let cat = &s.engine().catalog;
    let layer = cat.by_key(key).ok_or_else(|| format!("no layer {key}"))?;
    if row >= cat.count(layer) {
        return Err(format!("{key} has no row {row}"));
    }
    let prefs = placewise_engine::names::Prefs::parse(languages, &[])?;
    let found = s
        .engine()
        .names
        .place(cat, layer, row, &prefs, None)
        .map_err(fail)?;
    Ok(match found {
        Some(p) => json!({
            "name": p.name,
            "name_en": p.name_en,
            "names": p.names.iter().map(|(text, tag, kind, source)| json!({
                "text": text, "tag": tag, "kind": kind, "source": source,
            })).collect::<Vec<_>>(),
        }),
        None => Json::Null,
    })
}

/// A layer's first zooms (geometry, labels): where the busiest tiles hold at most a bounded
/// number of vertices or points, and of labels (see the module's documentation).
fn zooms<C: Container>(s: &Session<C>, d: &Drawable) -> Result<(u8, u8), Failure> {
    let cat = &s.engine().catalog;
    let layer = d.sources[0].layer;
    // where the features are, and what each costs a tile: its vertices, or one point
    let items: Vec<(f64, f64, f64)> = if d.polygon {
        let boxes = cat.bboxes(layer).map_err(fail)?;
        let c = cat.packs()[cat.pack_of(layer)].container();
        let name = &d.name;
        let offsets = |f: &str| c.vector::<i64>(&format!("{name}/geom/{f}"), None).map_err(fail);
        let (feature, part, ring) = (offsets("feature")?, offsets("part")?, offsets("ring")?);
        boxes
            .iter()
            .enumerate()
            .map(|(r, b)| {
                let v0 = ring[part[feature[r] as usize] as usize];
                let v1 = ring[part[feature[r + 1] as usize] as usize];
                let (la, lo) = centre(b);
                // a feature costs every tile it meets: one alone never holds its layer back
                (la, lo, ((v1 - v0) as f64).min(VERTICES_PER_TILE / 4.0))
            })
            .collect()
    } else {
        let c = cat.coords(layer).map_err(fail)?;
        c.lat.iter().zip(&c.lon).map(|(&la, &lo)| (la, lo, 1.0)).collect()
    };
    let banded = d.sources.iter().any(|src| !src.bands.is_empty());
    let minzoom = if banded {
        0
    } else if d.polygon {
        first_zoom(&items, VERTICES_PER_TILE)
    } else {
        first_zoom(&items, POINTS_AT_MINZOOM)
    };
    if !d.polygon {
        // a tile labels its most important points only
        return Ok((minzoom, minzoom));
    }
    let ones: Vec<(f64, f64, f64)> = items.iter().map(|&(la, lo, _)| (la, lo, 1.0)).collect();
    Ok((minzoom, first_zoom(&ones, LABELS_AT_MINZOOM).max(minzoom)))
}

impl Drawable {
    /// The first zoom of its geometry and of its labels (worked out on first use).
    fn zooms<C: Container>(&self, s: &Session<C>) -> Result<(u8, u8), Failure> {
        if let Some(z) = self.zooms.get() {
            return Ok(*z);
        }
        let z = zooms(s, self)?;
        Ok(*self.zooms.get_or_init(|| z))
    }

    /// What ranks its features, larger first (None: the pack's order).
    fn importance<C: Container>(&self, s: &Session<C>) -> Result<Option<Arc<Vec<f64>>>, Failure> {
        if let Some(i) = self.importance.get() {
            return Ok(i.clone());
        }
        let cat = &s.engine().catalog;
        let layer = self.sources[0].layer;
        let made = match IMPORTANCE.iter().find(|f| cat.has_field(layer, f)) {
            Some(f) => cat.f64s(layer, f).map_err(fail)?.map(|v| {
                Arc::new(
                    v.iter()
                        .map(|x| if x.is_finite() && *x > -1e15 { *x } else { 0.0 })
                        .collect(),
                )
            }),
            None => None,
        };
        Ok(self.importance.get_or_init(|| made).clone())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn projection_and_boxes_agree() {
        let p = Proj::new(1, 1, 0);
        let (x, y) = p.xy(0.0, 0.0);
        assert!(x.abs() < 1e-6 && (y - 4096.0).abs() < 1e-6);
        let b = tile_box(1, 1, 0, 0.0);
        assert!((b[0] - 0.0).abs() < 1e-9 && (b[1] - 0.0).abs() < 1e-9 && (b[3] - 180.0).abs() < 1e-9);
        assert!((b[2] - MAX_LAT).abs() < 1e-6);
    }

    #[test]
    fn boxes_meet_across_the_antimeridian() {
        let fiji = [-21.0, 177.0, -12.0, -178.0];
        assert!(meets(&fiji, &[-20.0, -179.0, -15.0, -178.5]));
        assert!(meets(&fiji, &[-20.0, 178.0, -15.0, 179.0]));
        assert!(!meets(&fiji, &[-20.0, 0.0, -15.0, 10.0]));
    }

    #[test]
    fn clipping_keeps_the_inside() {
        let ring = vec![(-100.0, -100.0), (200.0, -100.0), (200.0, 200.0), (-100.0, 200.0)];
        let c = clip(&ring, 0.0, 100.0);
        let q = quantise(&c, 0.0);
        assert_eq!(q.len(), 4);
        assert!(
            q.iter()
                .all(|&(x, y)| (0..=100).contains(&x) && (0..=100).contains(&y))
        );
        assert!(clip(&[(200.0, 200.0), (300.0, 200.0), (300.0, 300.0)], 0.0, 100.0).is_empty());
    }

    #[test]
    fn a_label_sits_inside_a_c_shape() {
        // a C: its centroid falls in the gap
        let c = vec![
            (0.0, 0.0),
            (10.0, 0.0),
            (10.0, 2.0),
            (2.0, 2.0),
            (2.0, 8.0),
            (10.0, 8.0),
            (10.0, 10.0),
            (0.0, 10.0),
        ];
        let (x, y) = label_point(&c).unwrap();
        assert!(x < 2.0 && (0.0..=10.0).contains(&y), "{x},{y}");
    }

    #[test]
    fn first_zooms_spread_the_load() {
        // a thousand points in one place: one tile holds them all until they spread
        let dense: Vec<(f64, f64, f64)> = (0..1000)
            .map(|i| (45.0 + f64::from(i) * 1e-3, 7.0, 1.0))
            .collect();
        assert_eq!(first_zoom(&dense, 4_000.0), 0);
        assert!(first_zoom(&dense, 100.0) > 6);
        assert_eq!(centre(&[-20.0, 170.0, -10.0, -170.0]), (-15.0, 180.0));
    }

    #[test]
    fn an_areas_box_leaves_far_parts_out() {
        let mainland = [42.0, -5.0, 51.0, 8.0];
        let island = [41.0, 8.5, 43.0, 9.5];
        let overseas = [2.0, -54.0, 6.0, -51.0];
        let shown = main_box(&[overseas, island, mainland]);
        assert_eq!(shown.as_deref(), Some("41.000,-5.000,51.000,9.500"));
        assert_eq!(main_box(&[]), None);
    }
}
