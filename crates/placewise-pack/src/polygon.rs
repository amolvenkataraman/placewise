//! Polygon layers: which feature contains a point, through the grid index, with the exact integer
//! test of [`crate::geometry`] (docs/pack-format-schema2.md, "Polygon layers", "Grid index").

use std::borrow::Cow;
use std::sync::OnceLock;
use std::sync::atomic::{AtomicU8, Ordering};

use crate::container::{ContainerExt, Frames};
use crate::edges::{EdgeTree, Features, Prebuilt, Tree};
use crate::error::Error;
use crate::geometry::{Bands, BandsRef, Coord, Rings, RingsOf, SCAN_EDGES, e7_point};
use crate::layer::{Layer, Stored};
use crate::manifest::{GridMeta, Kind};
use crate::probe::{self, Limits, Region};
use crate::source::Shared;
use crate::sphere::{angle_to_km, cross, dot, km_to_angle, lat_lon, unit};

/// The cut grid of a polygon layer, with the world grid it is cut from.
struct Grid<'a> {
    meta: GridMeta,
    cell: Cow<'a, [i64]>,
    items: Cow<'a, [i32]>,
    inside: Cow<'a, [i32]>,
}

/// Rows and columns of the world grid of `cell_deg` (rounded first, so 180 / 0.1 is 1800).
fn world_shape(cell_deg: f64) -> (i64, i64) {
    let round9 = |x: f64| (x * 1e9).round() / 1e9;
    (
        round9(180.0 / cell_deg).ceil() as i64,
        round9(360.0 / cell_deg).ceil() as i64,
    )
}

/// The stored cell of e7 point p in a cut grid, None off the grid (docs/pack-format-schema2.md, "Grid
/// index").
pub(crate) fn grid_cell(meta: &GridMeta, p: (i32, i32)) -> Option<usize> {
    let (row, col) = world_cell(meta, p);
    stored_cell(meta, row, col)
}

/// The world grid's (row, col) of e7 point p, clamped to the grid.
fn world_cell(meta: &GridMeta, (lat, lon): (i32, i32)) -> (i64, i64) {
    let (world_rows, world_cols) = world_shape(meta.cell_deg);
    let e7 = meta.cell_deg * 1e7;
    let cell_e7 = ((e7 - e7.round()).abs() < 1e-6 && e7 >= 1.0).then(|| e7.round() as i64);
    let (row, col) = match cell_e7 {
        Some(c) => (
            (i64::from(lat) + 900_000_000) / c,
            (i64::from(lon) + 1_800_000_000) / c,
        ),
        None => {
            let deg = meta.cell_deg;
            let at = |v: i32, base: f64| ((f64::from(v) / 1e7 + base) / deg).floor() as i64;
            (at(lat, 90.0), at(lon, 180.0))
        }
    };
    (row.clamp(0, world_rows - 1), col.clamp(0, world_cols - 1))
}

/// The stored cell of the world grid's (row, col), None off the cut grid.
fn stored_cell(meta: &GridMeta, row: i64, col: i64) -> Option<usize> {
    let (_, world_cols) = world_shape(meta.cell_deg);
    let row = row - meta.row0 as i64;
    let col = (col - meta.col0 as i64).rem_euclid(world_cols);
    let (rows, cols) = (meta.rows as i64, meta.cols as i64);
    (row >= 0 && row < rows && col < cols).then(|| (row * cols + col) as usize)
}

impl Grid<'_> {
    /// The stored cell of a point, None off the grid.
    fn cell(&self, p: (i32, i32)) -> Option<usize> {
        grid_cell(&self.meta, p)
    }

    fn candidates(&self, cell: usize) -> &[i32] {
        &self.items[self.cell[cell] as usize..self.cell[cell + 1] as usize]
    }
}

/// Where a polygon layer's vertices are read from.
enum Verts<'a> {
    /// whole arrays: mapped in place, or decoded once
    Whole {
        lat: Cow<'a, [i32]>,
        lon: Cow<'a, [i32]>,
    },
    /// a compressed schema-3 pack's sections, each feature's vertices read when it is asked
    /// about, through the pack's bounded frame cache (docs/pack-format.md, "Installed form");
    /// either axis may be stored raw (the writer picks each section's codec) and read in place
    Framed { lat: Axis<'a>, lon: Axis<'a> },
}

/// One coordinate axis of a layer with framed vertices.
enum Axis<'a> {
    Whole(Cow<'a, [i32]>),
    Framed(String),
}

/// One feature of a layer read by range, decoded: its vertices `base..base + lat.len()`.
pub(crate) struct Shape {
    base: usize,
    lat: Box<[i32]>,
    lon: Box<[i32]>,
}

/// A layer's bands as a pack stores them (docs/pack-format.md, "Prebuilt indexes"): feature f's
/// band starts are `start[feature[f]..feature[f + 1]]` (none: not stored), offsets into `edges`.
struct StoredBands<'a> {
    feature: Cow<'a, [u32]>,
    start: Cow<'a, [u32]>,
    edges: Cow<'a, [u32]>,
}

/// A layer's per-feature prebuilt indexes, read in place: every feature's border tree and bands.
#[derive(Default)]
struct PerFeature<'a> {
    trees: Option<Features<'a>>,
    bands: Option<StoredBands<'a>>,
}

/// How a layer's per-feature indexes are read, decided once per layer ([`crate::layer::LayerCache`]).
#[derive(Default)]
pub(crate) struct Held {
    trees: Hold,
    bands: Hold,
}

#[derive(Default)]
enum Hold {
    /// none, or not valid ones: built per feature
    #[default]
    Absent,
    /// the sections' shared owners (a memory map), checked
    Shared(Vec<Shared>),
    /// borrowed from the pack's bytes, read again by each layer opened (bytes in memory)
    Borrowed,
}

/// A raw section's elements, in place (aligned, as raw sections are).
fn view<T: crate::array::Element>(s: &Shared) -> Cow<'_, [T]> {
    crate::array::cast::<T>(Cow::Borrowed(s.bytes()))
}

/// Whether stored bands' feature offsets fit a layer of `n` features (each feature's bands are
/// checked when first used: [`BandsRef::check`]).
fn bands_valid(n: usize, feature: &[u32], start: &[u32], _edges: &[u32]) -> bool {
    feature.len() == n + 1
        && feature.first().is_some_and(|&s| s == 0)
        && feature.windows(2).all(|w| w[0] <= w[1])
        && feature.last().is_some_and(|&e| e as usize == start.len())
}

impl Shape {
    fn fill<'s>(&'s self, rings: &mut Rings<'s>) {
        rings.lat = Coord::Part {
            data: &self.lat,
            base: self.base,
        };
        rings.lon = Coord::Part {
            data: &self.lon,
            base: self.base,
        };
    }
}

/// A polygon layer of an open pack.
pub struct PolygonLayer<'a> {
    layer: Layer<'a>,
    verts: Verts<'a>,
    /// number of vertices
    vertices: usize,
    ring: Cow<'a, [i64]>,
    part: Cow<'a, [i64]>,
    feature: Cow<'a, [i64]>,
    bbox: Cow<'a, [i32]>,
    grid: Grid<'a>,
    /// schema 3: each row's rank where the lower row used to win
    priority: Option<Cow<'a, [u32]>>,
    per_feature: OnceLock<PerFeature<'a>>,
}

impl<'a> PolygonLayer<'a> {
    pub(crate) fn new(layer: Layer<'a>) -> Result<Self, Error> {
        if layer.meta.kind != Kind::Polygon {
            return Err(Error::Format(format!(
                "layer {:?} is not a polygon layer",
                layer.name()
            )));
        }
        let c = layer.c;
        let n = layer.meta.count;
        let geom = |f: &str| layer.path(&format!("geom/{f}"));
        let (bshape, bbox) = c.typed::<i32>(&geom("bbox"))?;
        if bshape.first().copied().unwrap_or(0) != n || bbox.len() as u64 != n * 4 {
            return Err(Error::Format(format!(
                "{}: shape {bshape:?}, expected ({n}, 4)",
                geom("bbox")
            )));
        }
        let meta = match layer.cache.grid.get() {
            Some(m) => *m,
            None => {
                let path = layer.path("grid/meta.json");
                let doc = c
                    .json(&path)?
                    .ok_or_else(|| Error::Format(format!("{path}: missing")))?;
                let parsed = GridMeta::parse(&doc).map_err(|e| Error::Format(format!("{path}: {e}")))?;
                *layer.cache.grid.get_or_init(|| parsed)
            }
        };
        let cells = meta.rows * meta.cols;
        let grid_path = |f: &str| layer.path(&format!("grid/{f}"));
        let (lat_path, lon_path) = (geom("lat"), geom("lon"));
        let length = |path: &str| -> Result<u64, Error> {
            match c.array_info(path)? {
                Some(info) if info.dtype == crate::Dtype::I4 && info.shape.len() == 1 => Ok(info.shape[0]),
                Some(info) => Err(Error::Format(format!(
                    "{path}: {:?} {:?}, expected (n,) i4",
                    info.dtype, info.shape
                ))),
                None => Err(Error::Format(format!("{path}: missing"))),
            }
        };
        let vertices = length(&lat_path)?;
        if length(&lon_path)? != vertices {
            return Err(Error::Format(format!(
                "{}: geom/lat and geom/lon differ in length",
                layer.name()
            )));
        }
        let verts = if c.framed(&lat_path)? || c.framed(&lon_path)? {
            let axis = |path: String| -> Result<Axis<'_>, Error> {
                Ok(if c.framed(&path)? {
                    Axis::Framed(path)
                } else {
                    Axis::Whole(c.vector(&path, Some(vertices))?)
                })
            };
            Verts::Framed {
                lat: axis(lat_path)?,
                lon: axis(lon_path)?,
            }
        } else {
            Verts::Whole {
                lat: c.vector(&lat_path, Some(vertices))?,
                lon: c.vector(&lon_path, Some(vertices))?,
            }
        };
        let out = Self {
            verts,
            vertices: vertices as usize,
            ring: c.vector(&geom("ring"), None)?,
            part: c.vector(&geom("part"), None)?,
            feature: c.vector(&geom("feature"), Some(n + 1))?,
            bbox,
            grid: Grid {
                meta,
                cell: c.vector(&grid_path("cell"), Some(cells + 1))?,
                items: c.vector(&grid_path("items"), None)?,
                inside: c.vector(&grid_path("inside"), Some(cells))?,
            },
            priority: layer.priority()?,
            layer,
            per_feature: OnceLock::new(),
        };
        let checked = out.layer.cache.checked.get_or_init(|| out.check());
        checked.clone().map_err(Error::Format)?;
        Ok(out)
    }

    /// Offsets ascending and within their arrays, grid entries naming real features: checked
    /// once per layer, so no query can index out of bounds.
    fn check(&self) -> Result<(), String> {
        let name = self.layer.name();
        Rings::flat(&[], &[], &self.ring, &self.part, &self.feature)
            .check(self.count(), self.vertices)
            .map_err(|e| format!("layer {name:?}: {e}"))?;
        let (n, items) = (self.count() as i64, self.grid.items.len() as i64);
        let cell = &self.grid.cell;
        if cell.first().is_some_and(|&s| s != 0)
            || cell.windows(2).any(|w| w[0] > w[1])
            || cell.last().is_some_and(|&e| e != items)
            || self.grid.items.iter().any(|&f| f < 0 || i64::from(f) >= n)
            || self.grid.inside.iter().any(|&f| f < -1 || i64::from(f) >= n)
        {
            return Err(format!("layer {name:?}: inconsistent grid"));
        }
        Ok(())
    }

    /// The layer's properties.
    pub fn layer(&self) -> Layer<'a> {
        self.layer
    }

    /// Number of features.
    pub fn count(&self) -> usize {
        self.layer.count()
    }

    /// The grid's `meta.json`.
    pub fn grid_meta(&self) -> GridMeta {
        self.grid.meta
    }

    /// Feature f's rings, every part's in order (outer ring, then its holes), each as its stored
    /// (lat, lon) vertices in degrees; None when they can't be read (the error kept for
    /// [`crate::Pack::take_read_error`]).
    pub fn rings_of(&self, f: usize) -> Option<Vec<Vec<(f64, f64)>>> {
        if f >= self.count() {
            return None;
        }
        self.with_rings(f, |rings| {
            rings
                .rings(f)
                .map(|r| {
                    let (vs, ve) = (rings.ring[r] as usize, rings.ring[r + 1] as usize);
                    (vs..ve)
                        .map(|i| {
                            (
                                f64::from(rings.lat.get(i)) / 1e7,
                                f64::from(rings.lon.get(i)) / 1e7,
                            )
                        })
                        .collect()
                })
                .collect()
        })
    }

    /// Call `body` with rings holding feature f's vertices (all of them when they are whole);
    /// None when they can't be read, the error kept for [`crate::Pack::take_read_error`].
    fn with_rings<R>(&self, f: usize, body: impl FnOnce(&Rings<'_>) -> R) -> Option<R> {
        let mut rings = Rings::flat(&[], &[], &self.ring, &self.part, &self.feature);
        match &self.verts {
            Verts::Whole { lat, lon } => {
                rings.lat = Coord::Slice(lat);
                rings.lon = Coord::Slice(lon);
                Some(body(&rings))
            }
            Verts::Framed { lat, lon } => {
                if let Some(shape) = self.shapes().get(f).and_then(OnceLock::get) {
                    shape.fill(&mut rings);
                    return Some(body(&rings));
                }
                let vs = rings.vertices(f);
                let read = |axis: &Axis<'_>| match axis {
                    Axis::Whole(_) => Ok(None),
                    Axis::Framed(path) => self
                        .layer
                        .c
                        .array_frames(path, vs.start as u64, vs.end as u64)?
                        .ok_or_else(|| Error::Format(format!("{path}: no frames")))
                        .map(Some),
                };
                fn coord<'r>(axis: &'r Axis<'_>, frames: &'r Option<Frames>) -> Coord<'r> {
                    match (axis, frames) {
                        (_, Some(a)) => Coord::Frames {
                            frames: &a.frames,
                            per: a.per,
                            first: a.first,
                        },
                        (Axis::Whole(whole), None) => Coord::Slice(whole),
                        (Axis::Framed(_), None) => Coord::Slice(&[]),
                    }
                }
                match read(lat).and_then(|a| Ok((a, read(lon)?))) {
                    Ok((a, b)) => {
                        rings.lat = coord(lat, &a);
                        rings.lon = coord(lon, &b);
                        Some(body(&rings))
                    }
                    Err(e) => {
                        self.layer.cache.note_error(e);
                        None
                    }
                }
            }
        }
    }

    fn shapes(&self) -> &[OnceLock<Shape>] {
        self.layer
            .cache
            .shapes
            .get_or_init(|| (0..self.count()).map(|_| OnceLock::new()).collect())
    }

    /// Call `body` with rings holding feature f's vertices, kept for the layer's life where they
    /// are decoded (a layer read by range keeps a decoded copy of the vertices of each feature it
    /// has tested or measured, so neither decodes twice). None when they can't be read.
    fn with_vertices<R>(&self, f: usize, body: impl FnOnce(&Rings<'_>) -> R) -> Option<R> {
        if let Verts::Whole { .. } = self.verts {
            return self.with_rings(f, body);
        }
        let slot = &self.shapes()[f];
        if slot.get().is_none() {
            let made = self.with_rings(f, |rings| {
                let vs = rings.vertices(f);
                Shape {
                    base: vs.start,
                    lat: vs.clone().map(|i| rings.lat.get(i)).collect(),
                    lon: vs.map(|i| rings.lon.get(i)).collect(),
                }
            })?;
            let _ = slot.set(made);
        }
        let shape = slot.get().expect("just set");
        let mut rings = Rings::flat(&[], &[], &self.ring, &self.part, &self.feature);
        shape.fill(&mut rings);
        Some(body(&rings))
    }

    /// Call `body` with rings holding feature f's vertices and, for a feature of more than
    /// [`SCAN_EDGES`] edges, its bands: the pack's (checked on first use), else built on first
    /// use and kept for the layer's life. None when its vertices can't be read.
    fn with_shape<R>(&self, f: usize, body: impl FnOnce(&Rings<'_>, Option<BandsRef<'_>>) -> R) -> Option<R> {
        let [south, _, north, _] = self.bbox(f);
        self.with_vertices(f, |rings| {
            if rings.edge_count(f) <= SCAN_EDGES || !Bands::fits(self.vertices) {
                return body(rings, None);
            }
            if let Some(stored) = self.stored_bands(rings, f, south, north) {
                return body(rings, Some(stored));
            }
            let all = self
                .layer
                .cache
                .bands
                .get_or_init(|| (0..self.count()).map(|_| OnceLock::new()).collect());
            body(
                rings,
                Some(
                    all[f]
                        .get_or_init(|| Bands::build(rings, f, south, north))
                        .as_ref(),
                ),
            )
        })
    }

    /// Feature f's bands as the pack stores them, None when it stores none for it (or not
    /// valid ones: they are then built).
    fn stored_bands(&self, rings: &Rings<'_>, f: usize, south: i32, north: i32) -> Option<BandsRef<'_>> {
        let stored = self.per_feature().bands.as_ref()?;
        let (s, e) = (stored.feature[f] as usize, stored.feature[f + 1] as usize);
        if s == e {
            return None;
        }
        let start = &stored.start[s..e];
        let state = &self
            .layer
            .cache
            .band_checks
            .get_or_init(|| (0..self.count()).map(|_| AtomicU8::new(0)).collect())[f];
        let mut ok = state.load(Ordering::Relaxed);
        if ok == 0 {
            ok = if BandsRef::check(rings, f, south, north, start, &stored.edges) {
                1
            } else {
                2
            };
            state.store(ok, Ordering::Relaxed);
        }
        (ok == 1).then(|| BandsRef::of(rings, f, south, north, start, &stored.edges))
    }

    /// The layer's per-feature prebuilt indexes, read in place where the pack stores them and
    /// its source holds them (a memory map, bytes in memory): a range reader builds each
    /// feature's instead, so it never fetches them whole. Checked once per layer, and held by
    /// the sections' shared owner where the container hands one out, so a layer opened again
    /// finds them without a lookup.
    fn per_feature(&self) -> &PerFeature<'a> {
        self.per_feature.get_or_init(|| {
            let held: &'a Held = self.layer.cache.per_feature.get_or_init(|| self.hold());
            let trees = match &held.trees {
                Hold::Shared(v) => Some(Features::trusted(
                    view(&v[0]),
                    view(&v[1]),
                    view(&v[2]),
                    view(&v[3]),
                )),
                Hold::Borrowed => self.read_trees().ok().flatten(),
                Hold::Absent => None,
            };
            let bands = match &held.bands {
                Hold::Shared(v) => Some(StoredBands {
                    feature: view(&v[0]),
                    start: view(&v[1]),
                    edges: view(&v[2]),
                }),
                Hold::Borrowed => self.read_bands().ok().flatten(),
                Hold::Absent => None,
            };
            PerFeature { trees, bands }
        })
    }

    /// How the layer's per-feature indexes are read: decided, and checked, once.
    fn hold(&self) -> Held {
        let l = &self.layer;
        let hold = |names: &[&str],
                    valid: &dyn Fn(&[Shared]) -> bool,
                    read: &dyn Fn() -> bool|
         -> Result<Hold, Error> {
            for rel in names {
                if !l.c.in_place(&l.path(rel))? {
                    return Ok(Hold::Absent);
                }
            }
            let mut shared = Vec::new();
            for rel in names {
                match l.c.shared(&l.path(rel))? {
                    Some(s) => shared.push(s),
                    None => return Ok(if read() { Hold::Borrowed } else { Hold::Absent }),
                }
            }
            Ok(if valid(&shared) {
                Hold::Shared(shared)
            } else {
                Hold::Absent
            })
        };
        let n = self.count();
        let trees = hold(
            &["ftree/start", "ftree/cap", "ftree/node", "ftree/kids"],
            &|v| {
                Features::stored(n, view(&v[0]), view(&v[1]), view(&v[2]), view(&v[3]))
                    .is_ok_and(|f| f.is_borrowed())
            },
            &|| self.read_trees().is_ok_and(|t| t.is_some()),
        );
        let bands = hold(
            &["pip/feature", "pip/start", "pip/edges"],
            &|v| bands_valid(n, &view(&v[0]), &view(&v[1]), &view(&v[2])),
            &|| self.read_bands().is_ok_and(|b| b.is_some()),
        );
        Held {
            trees: trees.unwrap_or(Hold::Absent),
            bands: bands.unwrap_or(Hold::Absent),
        }
    }

    /// The stored feature trees, borrowed from the pack (None when not stored or not valid).
    fn read_trees(&self) -> Result<Option<Features<'a>>, Error> {
        let l = &self.layer;
        let (Some((_, start)), Some((_, cap)), Some((_, meta)), Some((_, kids))) = (
            l.stored::<u32>("ftree/start")?,
            l.stored::<f64>("ftree/cap")?,
            l.stored::<u32>("ftree/node")?,
            l.stored::<u32>("ftree/kids")?,
        ) else {
            return Ok(None);
        };
        Ok(Features::stored(self.count(), start, cap, meta, kids)
            .ok()
            .filter(Features::is_borrowed))
    }

    /// The stored bands, borrowed from the pack (None when not stored or not valid).
    fn read_bands(&self) -> Result<Option<StoredBands<'a>>, Error> {
        let l = &self.layer;
        let (Some((_, feature)), Some((_, start)), Some((_, edges))) = (
            l.stored::<u32>("pip/feature")?,
            l.stored::<u32>("pip/start")?,
            l.stored::<u32>("pip/edges")?,
        ) else {
            return Ok(None);
        };
        let borrowed = [&feature, &start, &edges]
            .iter()
            .all(|c| matches!(c, Cow::Borrowed(_)));
        Ok(
            (borrowed && bands_valid(self.count(), &feature, &start, &edges)).then_some(StoredBands {
                feature,
                start,
                edges,
            }),
        )
    }

    /// Feature f's bbox (south, west, north, east) in e7.
    pub fn bbox(&self, f: usize) -> [i32; 4] {
        let b = &self.bbox[f * 4..f * 4 + 4];
        [b[0], b[1], b[2], b[3]]
    }

    fn in_bbox(&self, f: usize, (lat, lon): (i32, i32)) -> bool {
        let [south, west, north, east] = self.bbox(f);
        let in_lon = if west <= east {
            west <= lon && lon <= east
        } else {
            lon >= west || lon <= east
        };
        south <= lat && lat <= north && in_lon
    }

    /// Whether e7 point p lies in feature f (even-odd over all its rings).
    fn test(&self, f: usize, p: (i32, i32)) -> bool {
        if !self.in_bbox(f, p) {
            return false;
        }
        self.with_shape(f, |rings, bands| match bands {
            Some(b) => b.contains(rings, p),
            None => rings.contains_scan(f, p),
        })
        .unwrap_or(false)
    }

    fn first(&self, p: Option<(i32, i32)>, use_inside: bool) -> i64 {
        let Some(p) = p else { return -1 };
        let Some(cell) = self.grid.cell(p) else { return -1 };
        if use_inside && self.grid.inside[cell] >= 0 {
            return i64::from(self.grid.inside[cell]);
        }
        self.grid
            .candidates(cell)
            .iter()
            .map(|&f| f as usize)
            .find(|&f| self.test(f, p))
            .map_or(-1, |f| f as i64)
    }

    /// Index of the first feature containing each point (degrees), or -1. `use_inside`: answer
    /// from the grid's `inside` cells without geometry (the same answers; off for checks).
    pub fn query(&self, lat: &[f64], lon: &[f64], use_inside: bool) -> Vec<i64> {
        probe::check(lat, lon, |_, region, limits| {
            self.probe_pure(region, limits, None, use_inside)
        });
        lat.iter()
            .zip(lon)
            .map(|(&y, &x)| self.first(e7_point(y, x), use_inside))
            .collect()
    }

    /// Every feature containing one point, ascending.
    pub fn query_all(&self, lat: f64, lon: f64) -> Vec<i64> {
        probe::check(&[lat], &[lon], |_, region, limits| {
            self.probe_pure(region, limits, None, false)
        });
        let mut out = Vec::new();
        self.each(e7_point(lat, lon), |f| out.push(f as i64));
        out
    }

    fn each(&self, p: Option<(i32, i32)>, mut found: impl FnMut(usize)) {
        let Some(p) = p else { return };
        let Some(cell) = self.grid.cell(p) else { return };
        for &f in self.grid.candidates(cell) {
            if self.test(f as usize, p) {
                found(f as usize);
            }
        }
    }

    /// Every feature containing each point: (point, feature) pairs sorted by point then feature.
    pub fn query_every(&self, lat: &[f64], lon: &[f64]) -> (Vec<i64>, Vec<i64>) {
        probe::check(lat, lon, |_, region, limits| {
            self.probe_pure(region, limits, None, false)
        });
        let (mut points, mut features) = (Vec::new(), Vec::new());
        for (i, (&y, &x)) in lat.iter().zip(lon).enumerate() {
            self.each(e7_point(y, x), |f| {
                points.push(i as i64);
                features.push(f as i64);
            });
        }
        (points, features)
    }

    /// Whether each point lies in the feature given for it (-1: in none).
    pub fn contains(&self, lat: &[f64], lon: &[f64], features: &[i64]) -> Result<Vec<bool>, Error> {
        if let Some(bad) = features.iter().find(|&&f| f < -1 || f >= self.count() as i64) {
            return Err(Error::NotFound(format!(
                "feature index {bad} out of range for a layer of {}",
                self.count()
            )));
        }
        probe::check(lat, lon, |at, region, limits| {
            let only: Vec<usize> = at
                .iter()
                .filter_map(|&i| usize::try_from(features[i]).ok())
                .collect();
            self.probe_pure(region, limits, Some(&only), false)
        });
        Ok(lat
            .iter()
            .zip(lon)
            .zip(features)
            .map(|((&y, &x), &f)| f >= 0 && e7_point(y, x).is_some_and(|p| self.test(f as usize, p)))
            .collect())
    }
}

/// Areas on the sphere.
impl PolygonLayer<'_> {
    /// Feature f's area in km² on a sphere of `radius_km`: per part, its outer ring less its
    /// holes, each ring's exact spherical excess (Van Oosterom and Strackee, a fan of triangles
    /// from its first vertex; placewise.geo.shapes.area), summed over the parts.
    pub fn area_km2(&self, f: usize, radius_km: f64) -> f64 {
        self.with_rings(f, |r| {
            let (p0, p1) = (r.feature[f] as usize, r.feature[f + 1] as usize);
            let mut total = 0.0;
            for p in p0..p1 {
                let (r0, r1) = (r.part[p] as usize, r.part[p + 1] as usize);
                let mut excess = 0.0;
                for ring in r0..r1 {
                    let e = ring_excess(r, ring).abs();
                    excess += if ring == r0 { e } else { -e };
                }
                total += excess * radius_km * radius_km;
            }
            total
        })
        .unwrap_or(f64::NAN)
    }
}

/// The signed solid angle (steradians) of ring `ring`, a closing vertex equal to the first left
/// out.
fn ring_excess(r: &Rings<'_>, ring: usize) -> f64 {
    let (vs, mut ve) = (r.ring[ring] as usize, r.ring[ring + 1] as usize);
    if ve - vs > 1 && r.vertex(vs) == r.vertex(ve - 1) {
        ve -= 1;
    }
    if ve - vs < 3 {
        return 0.0;
    }
    let at = |i: usize| {
        let (lat, lon) = r.vertex(i);
        unit(f64::from(lat) / 1e7, f64::from(lon) / 1e7)
    };
    let a = at(vs);
    let mut sum = 0.0;
    let mut b = at(vs + 1);
    for i in vs + 2..ve {
        let c = at(i);
        let triple = dot(a, cross(b, c));
        let denominator = 1.0 + dot(b, a) + dot(b, c) + dot(c, a);
        sum += 2.0 * libm::atan2(triple, denominator);
        b = c;
    }
    sum
}

/// Distances to features' borders: great-circle arcs between the vertices, edges along ±180 (the
/// cuts of features crossing the antimeridian) not borders (crate::edges).
impl<'a> PolygonLayer<'a> {
    fn edge_tree(&self) -> &'a EdgeTree {
        self.layer.cache.edges.get_or_init(|| EdgeTree::new(self.count()))
    }

    /// The layer's border tree built from its vertices, whatever the pack stores
    /// ([`crate::prebuilt`]).
    pub(crate) fn built_top(&self) -> Tree<'static> {
        EdgeTree::new(self.count()).layer_tree(self)
    }

    /// Every feature's own border tree built from its vertices ([`crate::prebuilt`]).
    pub(crate) fn built_features(&self) -> Features<'static> {
        EdgeTree::feature_trees(self, self.count())
    }

    /// Every banded feature's bands built from its vertices ([`crate::prebuilt`]): feature
    /// offsets into the band starts (n + 1), the band starts (offsets into the edges), the edges.
    pub(crate) fn built_bands(&self) -> (Vec<u32>, Vec<u32>, Vec<u32>) {
        let (mut feature, mut start, mut edges) = (vec![0u32], Vec::new(), Vec::new());
        for f in 0..self.count() {
            let [south, _, north, _] = self.bbox(f);
            self.with_rings(f, |rings| {
                if rings.edge_count(f) > SCAN_EDGES && Bands::fits(self.vertices) {
                    let bands = Bands::build(rings, f, south, north);
                    let (s, e) = bands.parts();
                    let base = edges.len() as u32;
                    start.extend(s.iter().map(|&k| k + base));
                    edges.extend_from_slice(e);
                }
            });
            feature.push(start.len() as u32);
        }
        (feature, start, edges)
    }

    /// The layer's border tree as the pack stores it (`<layer>/edges/*`, docs/pack-format.md,
    /// "Prebuilt indexes"), read in place; None when the pack has none (or not a valid one: the
    /// tree is then built from the vertices, as before), and when the pack hands out copies of
    /// its bytes (a range source): the tree is then copied once into the layer's [`EdgeTree`].
    fn stored_top(&self) -> Option<Tree<'a>> {
        let read = || -> Result<Option<Tree<'a>>, Error> {
            let (Some((_, cap)), Some((_, meta)), Some((_, kids))) = (
                self.layer.stored::<f64>("edges/cap")?,
                self.layer.stored::<u32>("edges/node")?,
                self.layer.stored::<u32>("edges/kids")?,
            ) else {
                return Ok(None);
            };
            Ok(Tree::stored(self.count(), cap, meta, kids).ok())
        };
        let state = self.layer.cache.stored.get_or_init(|| match read() {
            Ok(Some(top)) if top.is_borrowed() => Stored::InPlace,
            Ok(Some(top)) => {
                self.edge_tree().set_layer(top.into_owned());
                Stored::Copied
            }
            Ok(None) => Stored::Absent,
            // a read that failed is the query's error; a section not as expected is only ignored
            Err(e @ Error::Read(_)) => {
                self.layer.cache.note_error(e);
                Stored::Absent
            }
            Err(_) => Stored::Absent,
        });
        if *state != Stored::InPlace {
            return None;
        }
        match read() {
            Ok(top) => top,
            Err(e) => {
                self.layer.cache.note_error(e);
                None
            }
        }
    }

    /// Distance (km) from each point to the borders of the feature given for it, outer rings and
    /// holes, inside or out; infinite for a non-finite point or a feature with no borders.
    pub fn nearest_edge_km(&self, lat: &[f64], lon: &[f64], features: &[i64]) -> Result<Vec<f64>, Error> {
        self.nearest_edge_km_within(lat, lon, features, None)
    }

    /// [`PolygonLayer::nearest_edge_km`] where it is within `max_km`; elsewhere some distance over
    /// `max_km` (None: any distance, exact). The search then opens only the caps within reach:
    /// for a test "within km?", far cheaper far from a large feature.
    pub fn nearest_edge_km_within(
        &self,
        lat: &[f64],
        lon: &[f64],
        features: &[i64],
        max_km: Option<f64>,
    ) -> Result<Vec<f64>, Error> {
        if let Some(bad) = features.iter().find(|&&f| f < 0 || f >= self.count() as i64) {
            return Err(Error::NotFound(format!(
                "row {bad} out of range for layer {:?} with {} rows",
                self.layer.name(),
                self.count()
            )));
        }
        // every feature's borders: the callers' candidates may depend on where the point is
        probe::check(lat, lon, |_, region, limits| match max_km {
            Some(km) => self.probe_clear(region, limits, km),
            None => Err(format!("{}: a distance at any range", self.layer.name())),
        });
        let tree = self.edge_tree();
        let rings: &dyn RingsOf = self;
        let pre = Prebuilt {
            top: None,
            features: self.per_feature().trees.as_ref(),
        };
        let limit = match max_km {
            Some(km) if km >= 0.0 => km_to_angle(km) * (1.0 + 1e-9) + 1e-12,
            Some(_) => 0.0,
            None => f64::INFINITY,
        };
        Ok(lat
            .iter()
            .zip(lon)
            .zip(features)
            .map(|((&y, &x), &f)| {
                if y.is_finite() && x.is_finite() {
                    angle_to_km(tree.feature_angle_within(rings, unit(y, x), f as usize, limit, pre))
                } else {
                    f64::INFINITY
                }
            })
            .collect())
    }

    /// Every feature whose borders come within `radius_km` of each point, at the nearest
    /// distance: (point, feature, km), sorted by point then feature.
    pub fn near_boundary(&self, lat: &[f64], lon: &[f64], radius_km: f64) -> (Vec<i64>, Vec<i64>, Vec<f64>) {
        let (mut points, mut features, mut km) = (Vec::new(), Vec::new(), Vec::new());
        if radius_km.is_nan() || radius_km < 0.0 || self.count() == 0 {
            return (points, features, km);
        }
        probe::check(lat, lon, |_, region, limits| {
            self.probe_clear(region, limits, radius_km)
        });
        let top = self.stored_top();
        let tree = self.edge_tree();
        let rings: &dyn RingsOf = self;
        let pre = Prebuilt {
            top: top.as_ref(),
            features: self.per_feature().trees.as_ref(),
        };
        let reach = km_to_angle(radius_km) * (1.0 + 1e-9) + 1e-12;
        for (i, (&y, &x)) in lat.iter().zip(lon).enumerate() {
            if !(y.is_finite() && x.is_finite() && y.abs() <= 90.0) {
                continue;
            }
            for (f, a) in tree.near(
                rings,
                unit(y, x),
                reach,
                |a| angle_to_km(a) <= radius_km,
                self.priority.as_deref(),
                pre,
            ) {
                points.push(i as i64);
                features.push(f as i64);
                km.push(angle_to_km(a));
            }
        }
        (points, features, km)
    }

    /// The feature whose borders are nearest each point, how far (km), and the nearest point of
    /// them (degrees); ties to the lower feature; (-1, inf, NaN, NaN) where none is within
    /// `max_km` (None: any distance).
    pub fn nearest_boundary(&self, lat: &[f64], lon: &[f64], max_km: Option<f64>) -> NearestBoundaries {
        let n = lat.len();
        let mut out = NearestBoundaries {
            feature: vec![-1; n],
            km: vec![f64::INFINITY; n],
            lat: vec![f64::NAN; n],
            lon: vec![f64::NAN; n],
        };
        let cap = max_km.unwrap_or(f64::INFINITY);
        if cap.is_nan() || cap < 0.0 || self.count() == 0 {
            return out;
        }
        probe::check(lat, lon, |_, region, limits| {
            self.probe_clear(region, limits, cap)
        });
        let top = self.stored_top();
        let tree = self.edge_tree();
        let rings: &dyn RingsOf = self;
        let pre = Prebuilt {
            top: top.as_ref(),
            features: self.per_feature().trees.as_ref(),
        };
        let limit = km_to_angle(cap) * (1.0 + 1e-9) + 1e-12;
        for (i, (&y, &x)) in lat.iter().zip(lon).enumerate() {
            if !(y.is_finite() && x.is_finite() && y.abs() <= 90.0) {
                continue;
            }
            let Some(near) = tree.nearest(rings, unit(y, x), limit, self.priority.as_deref(), pre) else {
                continue;
            };
            let km = angle_to_km(near.angle);
            if km <= cap {
                let (at_lat, at_lon) = lat_lon(near.at);
                out.feature[i] = near.feature as i64;
                out.km[i] = km;
                out.lat[i] = at_lat;
                out.lon[i] = at_lon;
            }
        }
        out
    }
}

/// Area probes ([`crate::probe`]).
impl PolygonLayer<'_> {
    /// For a probe: check that every point of the region within `km` of the batch's probed point
    /// would find no border within km either (a caller's own test, before a search it may skip).
    pub fn probe_near(&self, lat: &[f64], lon: &[f64], km: f64) {
        probe::check(lat, lon, |_, region, limits| self.probe_clear(region, limits, km));
    }

    /// For a probe: check that no point of the region lies within `km` of the borders of
    /// `features`.
    pub fn probe_near_features(&self, lat: &[f64], lon: &[f64], km: f64, features: &[i64]) {
        probe::check(lat, lon, |_, region, limits| {
            let mut wanted: Vec<i64> = features.to_vec();
            wanted.sort_unstable();
            probe::reaches(region, limits, km, |y, x, reach| {
                self.near_boundary(&[y], &[x], reach)
                    .1
                    .iter()
                    .any(|f| wanted.binary_search(f).is_ok())
            })
            .map_err(|why| format!("{}: {why}", self.layer.name()))
        });
    }

    /// Ok when no border of any feature lies within `km` of the region.
    fn probe_clear(&self, region: &Region, limits: &Limits, km: f64) -> Result<(), String> {
        if self.count() == 0 {
            return Ok(());
        }
        probe::reaches(region, limits, km, |lat, lon, reach| {
            !self.near_boundary(&[lat], &[lon], reach).0.is_empty()
        })
        .map_err(|why| format!("{}: {why}", self.layer.name()))
    }

    /// Ok when every point of the region lies in the same features (of `only`, when given): no
    /// feature's edge meets it. `first`: only the first feature containing a point matters (a
    /// `query` with the grid's inside cells), so it is enough that every grid cell the region
    /// touches is inside the same feature.
    fn probe_pure(
        &self,
        region: &Region,
        limits: &Limits,
        only: Option<&[usize]>,
        first: bool,
    ) -> Result<(), String> {
        let name = self.layer.name();
        if first && only.is_none() && self.inside_one(region, limits) {
            return Ok(());
        }
        let all: Vec<usize>;
        let features: &[usize] = match only {
            Some(f) => f,
            None => {
                all = (0..self.count()).collect();
                &all
            }
        };
        let (mut near, mut edges) = (0usize, 0usize);
        for &f in features {
            if !probe::plain_boxes(self.bbox(f)).into_iter().any(|b| {
                b[0] <= region.bbox[2]
                    && region.bbox[0] <= b[2]
                    && b[1] <= region.bbox[3]
                    && region.bbox[1] <= b[3]
            }) {
                continue;
            }
            near += 1;
            if near > limits.features {
                return Err(format!(
                    "{name}: more than {} features near the area",
                    limits.features
                ));
            }
            let met = self
                .with_rings(f, |r| {
                    let mut met = false;
                    for (a, b) in r.edges(f) {
                        edges += 1;
                        if region.meets_segment(r.vertex(a), r.vertex(b)) {
                            met = true;
                            break;
                        }
                    }
                    met
                })
                .ok_or_else(|| format!("{name}: feature {f} could not be read"))?;
            if met {
                return Err(format!("{name}: feature {f} has an edge in the area"));
            }
            if edges > limits.edges {
                return Err(format!("{name}: more than {} edges near the area", limits.edges));
            }
        }
        Ok(())
    }

    /// Whether every grid cell the region's box touches is inside one and the same feature.
    fn inside_one(&self, region: &Region, limits: &Limits) -> bool {
        let meta = &self.grid.meta;
        let [s, w, n, e] = region.bbox;
        let (r0, c0) = world_cell(meta, (s, w));
        let (r1, c1) = world_cell(meta, (n, e));
        if (r1 - r0 + 1).saturating_mul(c1 - c0 + 1) > limits.cells as i64 * 16 {
            return false;
        }
        let mut found: Option<i32> = None;
        for row in r0..=r1 {
            for col in c0..=c1 {
                let Some(cell) = stored_cell(meta, row, col) else {
                    return false;
                };
                let f = self.grid.inside[cell];
                if f < 0 || found.is_some_and(|g| g != f) {
                    return false;
                }
                found = Some(f);
            }
        }
        found.is_some()
    }
}

impl RingsOf for PolygonLayer<'_> {
    fn with_feature(&self, f: usize, body: &mut dyn FnMut(&Rings<'_>)) {
        self.with_vertices(f, body);
    }

    fn with_feature_once(&self, f: usize, body: &mut dyn FnMut(&Rings<'_>)) {
        self.with_rings(f, body);
    }

    fn offsets(&self) -> Rings<'_> {
        Rings::flat(&[], &[], &self.ring, &self.part, &self.feature)
    }
}

/// [`PolygonLayer::nearest_boundary`]'s answers, one per point.
pub struct NearestBoundaries {
    pub feature: Vec<i64>,
    pub km: Vec<f64>,
    pub lat: Vec<f64>,
    pub lon: Vec<f64>,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn world_grid_shapes() {
        assert_eq!(world_shape(0.25), (720, 1440));
        assert_eq!(world_shape(0.1), (1800, 3600));
        assert_eq!(world_shape(1.0), (180, 360));
        assert_eq!(world_shape(0.7), (258, 515));
    }
}
