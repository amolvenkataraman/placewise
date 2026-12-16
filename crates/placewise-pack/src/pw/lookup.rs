//! Lookups by range reads alone: which feature of a polygon layer contains a point, the nearest
//! points of a point layer, and one row's values, each fetching only the frames it needs.
//!
//! These are the reads a phone or a browser makes without installing a pack (UC2, UC4). The
//! answers are the whole-array readers' ([`crate::PolygonLayer::query`],
//! [`crate::PointIndex::nearest`] over the layer, [`crate::Layer`]'s values), which the tests
//! hold them to: the same exact integer containment, the same haversine distances on the same
//! e7 values, ties to the lower priority.
//!
//! A step of a lookup asks for all the ranges it needs at once ([`Pw::prefetch`]), so on a
//! ranged source each step is one request per contiguous run of the file.

use serde_json::Value;

use crate::array::{Dtype, Element};
use crate::error::Error;
use crate::geometry::{crosses, e7_point};
use crate::ids::Template;
use crate::manifest::{FieldType, GridMeta, LayerMeta};
use crate::points::{Found, query_point};
use crate::polygon::grid_cell;
use crate::pw::Pw;
use crate::source::ByteSource;
use crate::sphere::{MEAN_RADIUS_KM, haversine_km};

/// Order of the Hilbert curve rows are sorted along.
pub const HILBERT_ORDER: u32 = 16;

/// Distance along the Hilbert curve of order `order` of cell (x, y) (each below 2^order).
pub fn hilbert(order: u32, x: u64, y: u64) -> u64 {
    let n = 1u64 << order;
    let (mut x, mut y) = (x, y);
    let mut d = 0u64;
    let mut s = n >> 1;
    while s > 0 {
        let rx = u64::from(x & s > 0);
        let ry = u64::from(y & s > 0);
        d += s * s * ((3 * rx) ^ ry);
        if ry == 0 {
            if rx == 1 {
                x = n - 1 - x;
                y = n - 1 - y;
            }
            core::mem::swap(&mut x, &mut y);
        }
        s >>= 1;
    }
    d
}

/// The order-16 cell of a point (degrees): x from longitude, y from latitude, clamped.
pub fn cell16(lat: f64, lon: f64) -> (u64, u64) {
    let n = 65536.0;
    let x = libm::floor((lon + 180.0) / 360.0 * n).clamp(0.0, n - 1.0);
    let y = libm::floor((lat + 90.0) / 180.0 * n).clamp(0.0, n - 1.0);
    (x as u64, y as u64)
}

impl<S: ByteSource> Pw<S> {
    fn layer_meta(&self, layer: &str) -> Result<LayerMeta, Error> {
        let mut doc = self.manifest()["layers"]
            .get(layer)
            .cloned()
            .ok_or_else(|| Error::NotFound(format!("no layer {layer:?}")))?;
        if let Some(o) = doc.as_object_mut() {
            o.insert("name".into(), Value::String(layer.into()));
        }
        LayerMeta::parse(doc)
    }

    /// The index sections (grids, offsets, bboxes, point cells, id lookups): their stored bytes
    /// in total.
    pub fn index_bytes(&self) -> u64 {
        self.sections()
            .iter()
            .filter(|s| is_index(&s.name))
            .map(|s| s.stored_length)
            .sum()
    }

    /// Fetch every index section in one go when they total at most `limit` stored bytes (the
    /// writer places them together after the manifest); returns whether it did.
    pub fn prefetch_index(&self, limit: u64) -> Result<bool, Error> {
        if self.index_bytes() > limit {
            return Ok(false);
        }
        let wants: Vec<(&str, u64, u64)> = self
            .sections()
            .iter()
            .filter(|s| is_index(&s.name))
            .map(|s| (s.name.as_str(), 0, s.raw_length))
            .collect();
        self.prefetch(&wants)?;
        Ok(true)
    }

    fn one<T: Element>(&self, name: &str, at: u64) -> Result<T, Error> {
        Ok(self.read_rows::<T>(name, at, at + 1)?[0])
    }

    /// Element range of an offset array as indexes.
    fn span(&self, name: &str, at: u64) -> Result<(u64, u64), Error> {
        let v: Vec<i64> = self.read_rows(name, at, at + 2)?;
        let ok = |x: i64| u64::try_from(x).map_err(|_| Error::Format(format!("{name}: negative offset")));
        Ok((ok(v[0])?, ok(v[1])?))
    }

    /// The first feature of polygon layer `layer` containing (lat, lon) (degrees), as
    /// [`crate::PolygonLayer::query`] answers it, read by range.
    pub fn first_match(&self, layer: &str, lat: f64, lon: f64) -> Result<Option<usize>, Error> {
        let meta = self.layer_meta(layer)?;
        let grid = self.manifest()["layers"][layer]
            .get("grid")
            .ok_or_else(|| Error::Format(format!("layer {layer:?} has no grid")))?;
        let grid = GridMeta::parse(grid)?;
        let Some(p) = e7_point(lat, lon) else {
            return Ok(None);
        };
        let Some(cell) = grid_cell(&grid, p) else {
            return Ok(None);
        };
        let path = |s: &str| format!("{layer}/{s}");
        let (inside, cells) = (path("grid/inside"), path("grid/cell"));
        let c = cell as u64;
        self.prefetch(&[(&inside, c * 4, c * 4 + 4), (&cells, c * 8, c * 8 + 16)])?;
        let whole: i32 = self.one(&inside, c)?;
        if whole >= 0 {
            return Ok(Some(whole as usize));
        }
        let (i0, i1) = self.span(&cells, c)?;
        let items: Vec<i32> = self.read_rows(&path("grid/items"), i0, i1)?;
        if items.is_empty() {
            return Ok(None);
        }
        let n = meta.count;
        let candidates: Vec<u64> = items
            .iter()
            .map(|&f| u64::try_from(f).ok().filter(|&f| f < n))
            .collect::<Option<_>>()
            .ok_or_else(|| Error::Format(format!("{layer}: grid names a missing feature")))?;
        // step: every candidate's bbox and feature offsets
        let (bbox, feature, part, ring) = (
            path("geom/bbox"),
            path("geom/feature"),
            path("geom/part"),
            path("geom/ring"),
        );
        let mut wants = Vec::new();
        for &f in &candidates {
            wants.push((bbox.as_str(), f * 16, f * 16 + 16));
            wants.push((feature.as_str(), f * 8, f * 8 + 16));
        }
        self.prefetch(&wants)?;
        let mut live = Vec::new();
        for &f in &candidates {
            let b: Vec<i32> = self.read_rows(&bbox, f, f + 1)?;
            if in_bbox(&b, p) {
                live.push((f, self.span(&feature, f)?));
            }
        }
        // step: parts, then rings, then vertices
        let wants: Vec<_> = live
            .iter()
            .map(|&(_, (p0, p1))| (part.as_str(), p0 * 8, p1 * 8 + 8))
            .collect();
        self.prefetch(&wants)?;
        let mut ringed = Vec::new();
        for &(f, (p0, p1)) in &live {
            let r0: i64 = self.one(&part, p0)?;
            let r1: i64 = self.one(&part, p1)?;
            ringed.push((f, r0 as u64, r1 as u64));
        }
        let wants: Vec<_> = ringed
            .iter()
            .map(|&(_, r0, r1)| (ring.as_str(), r0 * 8, r1 * 8 + 8))
            .collect();
        self.prefetch(&wants)?;
        let mut shaped = Vec::new();
        for &(f, r0, r1) in &ringed {
            let offs: Vec<i64> = self.read_rows(&ring, r0, r1 + 1)?;
            shaped.push((f, offs));
        }
        let (lat_s, lon_s) = (path("geom/lat"), path("geom/lon"));
        let mut wants = Vec::new();
        for (_, offs) in &shaped {
            let (v0, v1) = (offs[0] as u64, *offs.last().unwrap_or(&0) as u64);
            wants.push((lat_s.as_str(), v0 * 4, v1 * 4));
            wants.push((lon_s.as_str(), v0 * 4, v1 * 4));
        }
        self.prefetch(&wants)?;
        for (f, offs) in &shaped {
            let (v0, v1) = (offs[0] as u64, *offs.last().unwrap_or(&0) as u64);
            let la: Vec<i32> = self.read_rows(&lat_s, v0, v1)?;
            let lo: Vec<i32> = self.read_rows(&lon_s, v0, v1)?;
            let mut inside = false;
            for w in offs.windows(2) {
                let (vs, ve) = ((w[0] as u64 - v0) as usize, (w[1] as u64 - v0) as usize);
                for i in vs..ve {
                    let j = if i + 1 == ve { vs } else { i + 1 };
                    if crosses(p, (la[i], lo[i]), (la[j], lo[j])) {
                        inside = !inside;
                    }
                }
            }
            if inside {
                return Ok(Some(*f as usize));
            }
        }
        Ok(None)
    }

    /// The `k` points of point layer `layer` nearest (lat, lon) within `max_km` (None: any
    /// distance), nearest first, ties to the lower priority, as [`crate::PointIndex`] over the
    /// layer answers, read by range through the stored point cells (`pcell/start`).
    pub fn nearest_points(
        &self,
        layer: &str,
        lat: f64,
        lon: f64,
        k: usize,
        max_km: Option<f64>,
    ) -> Result<Vec<Found>, Error> {
        let meta = &self.manifest()["layers"][layer];
        let level = meta
            .get("pcell_level")
            .and_then(Value::as_u64)
            .ok_or_else(|| Error::Format(format!("layer {layer:?} has no point cells")))?
            as u32;
        if !(1..=HILBERT_ORDER).contains(&level) {
            return Err(Error::Format(format!("{layer}: pcell_level {level}")));
        }
        let cap = max_km.unwrap_or(f64::INFINITY);
        let Some((qlat, qlon)) = query_point(lat, lon) else {
            return Ok(Vec::new());
        };
        if k == 0 || cap.is_nan() || cap < 0.0 {
            return Ok(Vec::new());
        }
        let path = |s: &str| format!("{layer}/{s}");
        let (start, lat_s, lon_s, prio) = (
            path("pcell/start"),
            path("geom/lat"),
            path("geom/lon"),
            path("priority"),
        );
        let ranked = self.section(&prio).is_some();
        let side = 1u64 << level;
        let shift = HILBERT_ORDER - level;
        let (x16, y16) = cell16(qlat, qlon);
        let (qx, qy) = ((x16 >> shift) as i64, (y16 >> shift) as i64);
        let mut best: Vec<(Found, u64)> = Vec::with_capacity(k + 1);
        let mut r = 0i64;
        loop {
            // the cells of ring r
            let mut cells = Vec::new();
            for dy in -r..=r {
                let y = qy + dy;
                if y < 0 || y >= side as i64 {
                    continue;
                }
                for dx in -r..=r {
                    if dx.abs() != r && dy.abs() != r {
                        continue;
                    }
                    let x = (qx + dx).rem_euclid(side as i64);
                    cells.push(hilbert(level, x as u64, y as u64));
                }
            }
            cells.sort_unstable();
            cells.dedup();
            let wants: Vec<_> = cells
                .iter()
                .map(|&h| (start.as_str(), h * 4, h * 4 + 8))
                .collect();
            self.prefetch(&wants)?;
            let mut runs = Vec::new();
            for &h in &cells {
                let s: Vec<u32> = self.read_rows(&start, h, h + 2)?;
                if s[1] > s[0] {
                    runs.push((u64::from(s[0]), u64::from(s[1])));
                }
            }
            let mut wants = Vec::new();
            for &(a, b) in &runs {
                wants.push((lat_s.as_str(), a * 4, b * 4));
                wants.push((lon_s.as_str(), a * 4, b * 4));
                if ranked {
                    wants.push((prio.as_str(), a * 4, b * 4));
                }
            }
            self.prefetch(&wants)?;
            for &(a, b) in &runs {
                let la: Vec<i32> = self.read_rows(&lat_s, a, b)?;
                let lo: Vec<i32> = self.read_rows(&lon_s, a, b)?;
                let pr: Vec<u32> = if ranked {
                    self.read_rows(&prio, a, b)?
                } else {
                    Vec::new()
                };
                for j in 0..la.len() {
                    let row = a as usize + j;
                    let km = haversine_km(qlat, qlon, f64::from(la[j]) / 1e7, f64::from(lo[j]) / 1e7);
                    if km.is_nan() || km > cap {
                        continue;
                    }
                    let rank = if ranked { u64::from(pr[j]) } else { row as u64 };
                    let key = |x: &(Found, u64)| (x.0.km, x.1, x.0.index);
                    let cand = (Found { index: row, km }, rank);
                    if best.len() == k && cmp(key(&cand), key(&best[k - 1])).is_ge() {
                        continue;
                    }
                    let pos = best.partition_point(|b| cmp(key(b), key(&cand)).is_lt());
                    best.insert(pos, cand);
                    best.truncate(k);
                }
            }
            // everything outside the cells searched so far is at least `bound` away
            let bound = ring_bound(qlat, qlon, qx, qy, r, level);
            let kth = if best.len() == k {
                best[k - 1].0.km
            } else {
                f64::INFINITY
            };
            if bound.is_infinite() || bound > cap || kth < bound {
                break;
            }
            r += 1;
        }
        Ok(best.into_iter().map(|(f, _)| f).collect())
    }

    /// Row `row`'s value of every field of layer `layer`, in the manifest's field order: numbers
    /// as stored (nulls as their sentinel; NaN as null), bools, strings (ids derived from their
    /// template), read by range.
    pub fn values(&self, layer: &str, row: usize) -> Result<Vec<(String, Value)>, Error> {
        let meta = self.layer_meta(layer)?;
        if row as u64 >= meta.count {
            return Err(Error::NotFound(format!(
                "row {row} out of range for layer {layer:?} with {} rows",
                meta.count
            )));
        }
        let r = row as u64;
        let path = |s: &str| format!("{layer}/{s}");
        let mut wants = Vec::new();
        let names: Vec<String> = meta
            .fields
            .iter()
            .map(|f| path(&format!("col/{}", f.name)))
            .collect();
        for n in &names {
            if let Some(s) = self.section(n) {
                let w = s.row_bytes();
                wants.push((n.as_str(), r * w, r * w + w));
            }
        }
        self.prefetch(&wants)?;
        let mut out = Vec::with_capacity(meta.fields.len());
        for (f, name) in meta.fields.iter().zip(&names) {
            let v = match &f.ty {
                FieldType::Str => match &f.template {
                    Some(spec) => Value::String(self.derived_id(layer, &meta, spec, r)?),
                    None => {
                        let off: u32 = self.one(name, r)?;
                        Value::String(self.string_at(layer, u64::from(off))?)
                    }
                },
                FieldType::Number(d) => number(self, name, *d, r)?,
            };
            out.push((f.name.clone(), v));
        }
        Ok(out)
    }

    fn derived_id(
        &self,
        layer: &str,
        meta: &LayerMeta,
        spec: &crate::manifest::IdTemplateSpec,
        r: u64,
    ) -> Result<String, Error> {
        let template = Template::parse(&spec.template, &spec.repeat)?;
        if template.repeats() {
            return Err(Error::Format(format!(
                "{layer}: a repeating id template can't be read by range (the writer stores its repeats as exceptions)"
            )));
        }
        if spec.exceptions > 0 {
            let rows_s = format!("{layer}/col/id.except_rows");
            let rows: Vec<i32> = self.read_rows(&rows_s, 0, spec.exceptions)?;
            if let Ok(at) = rows.binary_search(&(r as i32)) {
                let off: u32 = self.one(&format!("{layer}/col/id.except_ids"), at as u64)?;
                return self.string_at(layer, u64::from(off));
            }
        }
        let mut values = Vec::new();
        for field in template.fields() {
            if meta.field(field).is_none() {
                return Err(Error::Format(format!(
                    "{layer}: template field {field:?} missing"
                )));
            }
            let off: u32 = self.one(&format!("{layer}/col/{field}"), r)?;
            values.push(self.string_at(layer, u64::from(off))?);
        }
        let refs: Vec<&str> = values.iter().map(String::as_str).collect();
        Ok(template.render(&refs, 1))
    }

    /// Row `row`'s stable feature id (`<layer>/fid`), None when the layer has none.
    pub fn fid(&self, layer: &str, row: usize) -> Result<Option<u64>, Error> {
        let name = format!("{layer}/fid");
        if self.section(&name).is_none() {
            return Ok(None);
        }
        self.one(&name, row as u64).map(Some)
    }

    /// The row of layer `layer` whose fid is `fid`, by binary search through `fid.order`.
    pub fn row_of_fid(&self, layer: &str, fid: u64) -> Result<Option<usize>, Error> {
        let (order, fids) = (format!("{layer}/fid.order"), format!("{layer}/fid"));
        let Some(s) = self.section(&order) else {
            return Ok(None);
        };
        let (mut lo, mut hi) = (0u64, s.shape[0]);
        while lo < hi {
            let mid = (lo + hi) / 2;
            let row: u32 = self.one(&order, mid)?;
            let f: u64 = self.one(&fids, u64::from(row))?;
            match f.cmp(&fid) {
                core::cmp::Ordering::Less => lo = mid + 1,
                core::cmp::Ordering::Greater => hi = mid,
                core::cmp::Ordering::Equal => return Ok(Some(row as usize)),
            }
        }
        Ok(None)
    }
}

fn cmp(a: (f64, u64, usize), b: (f64, u64, usize)) -> core::cmp::Ordering {
    a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)).then(a.2.cmp(&b.2))
}

fn number<S: ByteSource>(pw: &Pw<S>, name: &str, d: Dtype, r: u64) -> Result<Value, Error> {
    Ok(match d {
        Dtype::U1 => pw.one::<u8>(name, r)?.into(),
        Dtype::I1 => pw.one::<i8>(name, r)?.into(),
        Dtype::U2 => pw.one::<u16>(name, r)?.into(),
        Dtype::I2 => pw.one::<i16>(name, r)?.into(),
        Dtype::U4 => pw.one::<u32>(name, r)?.into(),
        Dtype::I4 => pw.one::<i32>(name, r)?.into(),
        Dtype::U8 => pw.one::<u64>(name, r)?.into(),
        Dtype::I8 => pw.one::<i64>(name, r)?.into(),
        Dtype::F4 => serde_json::Number::from_f64(f64::from(pw.one::<f32>(name, r)?))
            .map_or(Value::Null, Value::Number),
        Dtype::F8 => serde_json::Number::from_f64(pw.one::<f64>(name, r)?).map_or(Value::Null, Value::Number),
        Dtype::Bool => Value::Bool(pw.one::<u8>(name, r)? != 0),
    })
}

fn in_bbox(b: &[i32], (lat, lon): (i32, i32)) -> bool {
    let [south, west, north, east] = [b[0], b[1], b[2], b[3]];
    let in_lon = if west <= east {
        west <= lon && lon <= east
    } else {
        lon >= west || lon <= east
    };
    south <= lat && lat <= north && in_lon
}

/// Whether a section is one of the index sections a lookup reads first.
pub fn is_index(name: &str) -> bool {
    let Some((_, rest)) = name.split_once('/') else {
        return false;
    };
    matches!(
        rest,
        "grid/cell"
            | "grid/items"
            | "grid/inside"
            | "pcell/start"
            | "geom/bbox"
            | "geom/feature"
            | "geom/part"
            | "geom/ring"
            | "fid.order"
            | "col/id.except_rows"
            | "col/id.except_ids"
            | "names/fid.fence"
            | "names/start"
    ) && !name.starts_with("search/")
}

/// A lower bound (km) on the distance from (lat, lon) to any point outside the cells within
/// Chebyshev distance r of cell (qx, qy) at `level`; infinite once they cover the globe.
fn ring_bound(lat: f64, lon: f64, qx: i64, qy: i64, r: i64, level: u32) -> f64 {
    let side = (1i64 << level) as f64;
    let rad = core::f64::consts::PI / 180.0;
    let mut bound = f64::INFINITY;
    // latitude: a point further south or north is at least that arc away
    if qy - r > 0 {
        let south = (qy - r) as f64 * 180.0 / side - 90.0;
        bound = bound.min(((lat - south) * rad) * MEAN_RADIUS_KM);
    }
    if qy + r + 1 < side as i64 {
        let north = (qy + r + 1) as f64 * 180.0 / side - 90.0;
        bound = bound.min(((north - lat) * rad) * MEAN_RADIUS_KM);
    }
    // longitude: at least the distance to the nearest meridian not yet covered
    if 2 * r + 1 < side as i64 {
        let west = (qx - r) as f64 * 360.0 / side - 180.0;
        let east = (qx + r + 1) as f64 * 360.0 / side - 180.0;
        let dl = (lon - west).min(east - lon).max(0.0);
        let phi = lat * rad;
        let km = if dl >= 90.0 {
            (core::f64::consts::FRAC_PI_2 - phi.abs()) * MEAN_RADIUS_KM
        } else {
            libm::asin(libm::cos(phi) * libm::sin(dl * rad)) * MEAN_RADIUS_KM
        };
        bound = bound.min(km);
    }
    // rounding (stored e7 and the cell edges): a centimetre of margin
    bound - 1e-5
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hilbert_visits_neighbours() {
        // order 1: (0,0) (0,1) (1,1) (1,0)
        assert_eq!(
            [(0, 0), (0, 1), (1, 1), (1, 0)].map(|(x, y)| hilbert(1, x, y)),
            [0, 1, 2, 3]
        );
        // every step of the curve moves to a neighbouring cell
        let order = 4;
        let mut at = vec![(0u64, 0u64); 256];
        for x in 0..16 {
            for y in 0..16 {
                at[hilbert(order, x, y) as usize] = (x, y);
            }
        }
        for w in at.windows(2) {
            let d = w[0].0.abs_diff(w[1].0) + w[0].1.abs_diff(w[1].1);
            assert_eq!(d, 1, "{w:?}");
        }
        // nested: a level-L cell's order-16 cells are one run
        let (x, y) = (40_000u64, 12_345u64);
        assert_eq!(hilbert(16, x, y) >> 12, hilbert(10, x >> 6, y >> 6));
    }

    #[test]
    fn ring_bounds_are_lower_bounds() {
        // a point in the middle of cell (512, 256) at level 10: its ring-0 bound is under half a
        // cell, and nothing outside the ring is nearer
        let level = 10;
        let (lat, lon) = (0.1, 0.1);
        let (x, y) = cell16(lat, lon);
        let (qx, qy) = ((x >> 6) as i64, (y >> 6) as i64);
        let b = ring_bound(lat, lon, qx, qy, 0, level);
        assert!(b > 0.0 && b < 20.0, "{b}");
        let outside = (lat + 0.2, lon);
        assert!(haversine_km(lat, lon, outside.0, outside.1) >= b);
        assert!(ring_bound(lat, lon, qx, qy, 1 << level, level).is_infinite());
    }
}
