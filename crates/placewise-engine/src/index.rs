//! Nearest-neighbour search over chosen rows of a point layer (placewise.engine._index).

use placewise_pack::{Error, PointIndex};

use crate::catalog::Coords;

/// A [`PointIndex`] over some rows of a point layer, answering in those rows.
pub struct RowIndex {
    rows: Vec<usize>,
    index: Option<PointIndex<'static>>,
}

impl RowIndex {
    pub fn new(coords: &Coords, rows: Vec<usize>) -> Result<Self, Error> {
        let index = if rows.is_empty() {
            None
        } else {
            let lat = rows.iter().map(|&r| coords.lat[r]).collect();
            let lon = rows.iter().map(|&r| coords.lon[r]).collect();
            let rank = coords.rank.as_ref().map(|k| rows.iter().map(|&r| k[r]).collect());
            Some(PointIndex::ranked(lat, lon, rank).map_err(Error::Format)?)
        };
        Ok(Self { rows, index })
    }

    pub fn is_empty(&self) -> bool {
        self.rows.is_empty()
    }

    /// The k nearest rows within max_km, nearest first, ties to the lower position (the lower rank, for a schema-3 layer): (row, km).
    pub fn nearest(&self, lat: f64, lon: f64, k: usize, max_km: Option<f64>) -> Vec<(usize, f64)> {
        let Some(index) = &self.index else {
            return Vec::new();
        };
        index
            .nearest(lat, lon, k, max_km)
            .into_iter()
            .map(|f| (self.rows[f.index], f.km))
            .collect()
    }

    /// Every row within `km`, nearest first: (row, km).
    pub fn within(&self, lat: f64, lon: f64, km: f64) -> Vec<(usize, f64)> {
        let Some(index) = &self.index else {
            return Vec::new();
        };
        index
            .within(lat, lon, km)
            .into_iter()
            .map(|f| (self.rows[f.index], f.km))
            .collect()
    }
}

/// k nearest of a whole layer's index, padded: (rows, km) with -1 and inf where fewer.
pub fn padded(found: Vec<placewise_pack::Found>, k: usize) -> (Vec<i64>, Vec<f64>) {
    let mut rows = vec![-1i64; k];
    let mut km = vec![f64::INFINITY; k];
    for (j, f) in found.into_iter().take(k).enumerate() {
        rows[j] = f.index as i64;
        km[j] = f.km;
    }
    (rows, km)
}
