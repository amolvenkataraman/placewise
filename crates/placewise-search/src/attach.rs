//! A names pack attached by row (docs/pack-format.md, "The target's row in the names pack"): when
//! its manifest names the very target pack open, by content (`search.rows_fid_sha256`, the
//! target layers' `fid` section hashes) or, for a names pack built before that, by name and
//! version (`search.rows`), its `search/row` gives each entry's row there, so attaching reads
//! nothing up front. Each entry's columns are read when a query reaches it, a frame at a time, and
//! each frame is kept for the session. The entry's `fid` stays as a check: a matched entry's fid
//! must be its row's, or the names pack falls back to the join on fid ([`crate::index`]'s
//! `Resolved`).

use std::borrow::Cow;
use std::collections::BTreeMap;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};

use placewise_pack::{Container, Dtype, Error};

/// The frames of one section read so far, kept for the session: elements per frame, and each
/// frame once read.
#[derive(Default)]
pub(crate) struct FrameCache {
    slots: OnceLock<Slots>,
}

/// Elements per frame, and each frame once read.
type Slots = (usize, Vec<OnceLock<Arc<[u8]>>>);

/// An entry's (layer, row, PLACE_KINDS kind, rank, name kind).
pub(crate) type Fields = (u16, i32, u8, f32, u8);

/// What a names pack attached by row keeps across queries.
#[derive(Default)]
pub(crate) struct ByRow {
    /// `row`, `layer`, `kind`, `rank`, `name_kind`, `fid`: [`COLUMNS`]
    pub frames: [Arc<FrameCache>; 6],
    /// A matched entry's fid wasn't its row's: the pack is joined on fid from then on.
    pub failed: AtomicBool,
}

/// The names pack's entry columns read by row, in [`ByRow::frames`]' order.
pub(crate) const COLUMNS: [&str; 6] = [
    "names/row",
    "names/layer",
    "names/kind",
    "names/rank",
    "names/name_kind",
    "names/fid",
];

/// The target layers' fid columns' frames, shared by every names pack attached by row.
#[derive(Default)]
pub(crate) struct TargetFrames(Mutex<BTreeMap<String, Arc<FrameCache>>>);

impl TargetFrames {
    pub(crate) fn get(&self, layer: &str) -> Arc<FrameCache> {
        let Ok(mut map) = self.0.lock() else {
            return Arc::default();
        };
        Arc::clone(map.entry(layer.to_string()).or_default())
    }
}

/// One section of one pack as a query reads it: whole when the pack holds it in place or decoded
/// (a directory, a raw section, one read whole already), else frame by frame.
pub(crate) struct Col<'a, C: Container> {
    c: &'a C,
    name: String,
    dtype: Dtype,
    len: usize,
    whole: Option<Cow<'a, [u8]>>,
    frames: Arc<FrameCache>,
}

impl<'a, C: Container> Col<'a, C> {
    /// Section `name` of `c` (one-dimensional), None when `c` has none.
    pub(crate) fn open(c: &'a C, name: &str, frames: Arc<FrameCache>) -> Result<Option<Self>, Error> {
        let Some(info) = c.array_info(name)? else {
            return Ok(None);
        };
        if info.shape.len() != 1 {
            return Err(Error::Format(format!(
                "{name}: shape {:?}, expected (n,)",
                info.shape
            )));
        }
        let whole = if c.framed(name)? {
            None
        } else {
            Some(c.array(name)?.map(|(_, b)| b).unwrap_or_default())
        };
        Ok(Some(Self {
            c,
            name: name.to_string(),
            dtype: info.dtype,
            len: info.shape[0] as usize,
            whole,
            frames,
        }))
    }

    pub(crate) fn len(&self) -> usize {
        self.len
    }

    pub(crate) fn dtype(&self) -> Dtype {
        self.dtype
    }

    /// Element `i`'s bytes (little-endian).
    fn bytes(&self, i: usize) -> Result<Cow<'_, [u8]>, Error> {
        let size = self.dtype.size();
        if i >= self.len {
            return Err(Error::Format(format!(
                "{}: element {i} of {}",
                self.name, self.len
            )));
        }
        if let Some(w) = &self.whole {
            return Ok(Cow::Borrowed(&w[i * size..(i + 1) * size]));
        }
        let (per, slots) = match self.frames.slots.get() {
            Some(s) => s,
            None => {
                let f = self.read(i)?;
                let slots = (0..self.len.div_ceil(f.per)).map(|_| OnceLock::new()).collect();
                self.frames.slots.get_or_init(|| (f.per, slots))
            }
        };
        let k = i / per;
        let frame = match slots.get(k).and_then(OnceLock::get) {
            Some(f) => f,
            None => {
                let f = self.read(i)?;
                let frame = f
                    .frames
                    .first()
                    .ok_or_else(|| Error::Format(format!("{}: no frame for {i}", self.name)))?;
                slots[k].get_or_init(|| Arc::clone(frame))
            }
        };
        let at = (i % per) * size;
        frame
            .get(at..at + size)
            .map(Cow::Borrowed)
            .ok_or_else(|| Error::Format(format!("{}: frame {k} is short", self.name)))
    }

    fn read(&self, i: usize) -> Result<placewise_pack::Frames, Error> {
        self.c
            .array_frames(&self.name, i as u64, i as u64 + 1)?
            .ok_or_else(|| Error::Format(format!("{}: no frames", self.name)))
    }

    /// Element `i` of an unsigned integer column.
    pub(crate) fn uint(&self, i: usize) -> Result<u64, Error> {
        let b = self.bytes(i)?;
        Ok(match self.dtype {
            Dtype::U1 => u64::from(b[0]),
            Dtype::U2 => u64::from(u16::from_le_bytes([b[0], b[1]])),
            Dtype::U4 => u64::from(u32::from_le_bytes([b[0], b[1], b[2], b[3]])),
            Dtype::U8 => u64::from_le_bytes([b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7]]),
            d => {
                return Err(Error::Format(format!(
                    "{}: dtype {d:?}, expected unsigned",
                    self.name
                )));
            }
        })
    }

    /// Element `i` of an f4 column.
    pub(crate) fn f4(&self, i: usize) -> Result<f32, Error> {
        if self.dtype != Dtype::F4 {
            return Err(Error::Format(format!(
                "{}: dtype {:?}, expected F4",
                self.name, self.dtype
            )));
        }
        let b = self.bytes(i)?;
        Ok(f32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }
}

/// A names pack's entries read by row for one query.
pub(crate) struct Rows<'a, C: Container> {
    pub tags: Vec<String>,
    /// `COLUMNS`' order
    cols: Vec<Col<'a, C>>,
    /// the names pack's layer -> the target index's
    layer_map: Vec<Option<u16>>,
    /// names.json kinds -> PLACE_KINDS
    kinds: Vec<Option<u8>>,
    pub by_row: Arc<ByRow>,
}

/// Per layer of the target index: its row count and its fid column (shared by every names pack
/// attached to it by row, for a query).
pub(crate) type Targets<'a, C> = Vec<(usize, Option<Col<'a, C>>)>;

/// An entry read by row.
pub(crate) enum Checked<T> {
    Found(T),
    /// its layer isn't the target index's, or its row is past the layer's end
    Missing,
    /// its fid isn't its row's: the rows are for another build of the target
    Mismatch,
}

impl<'a, C: Container> Rows<'a, C> {
    /// The names pack's columns (`names`, of `c`) by row, when they all hold `n` entries and the
    /// rows are u2 or u4, and each of the target index's layers it is on (`targets`) has its
    /// fid column; None when any is missing.
    pub(crate) fn open(
        c: &'a C,
        by_row: Arc<ByRow>,
        tags: Vec<String>,
        layer_map: Vec<Option<u16>>,
        kinds: Vec<Option<u8>>,
        targets: &Targets<'a, C>,
    ) -> Result<Option<Self>, Error> {
        let mut cols = Vec::with_capacity(COLUMNS.len());
        for (name, frames) in COLUMNS.iter().zip(&by_row.frames) {
            match Col::open(c, name, Arc::clone(frames))? {
                Some(col) => cols.push(col),
                None => return Ok(None),
            }
        }
        let n = cols[5].len();
        if cols.iter().any(|col| col.len() != n) || !matches!(cols[0].dtype(), Dtype::U2 | Dtype::U4) {
            return Ok(None);
        }
        let checked = layer_map.iter().flatten().all(|&l| {
            targets
                .get(usize::from(l))
                .is_some_and(|(count, fid)| fid.as_ref().is_some_and(|f| f.len() == *count))
        });
        if !checked {
            return Ok(None);
        }
        Ok(Some(Self {
            tags,
            cols,
            layer_map,
            kinds,
            by_row,
        }))
    }

    pub(crate) fn len(&self) -> usize {
        self.cols[5].len()
    }

    /// Entry `i`'s layer in the names pack.
    pub(crate) fn own_layer(&self, i: usize) -> Result<u16, Error> {
        Ok(self.cols[1].uint(i)? as u16)
    }

    pub(crate) fn fid(&self, i: usize) -> Result<u64, Error> {
        self.cols[5].uint(i)
    }

    /// Entry `i`'s target layer and row, unchecked.
    fn place(&self, i: usize, targets: &Targets<'a, C>) -> Result<Option<(u16, usize)>, Error> {
        let own = self.own_layer(i)? as usize;
        let Some(layer) = self.layer_map.get(own).copied().flatten() else {
            return Ok(None);
        };
        let row = self.cols[0].uint(i)? as usize;
        let count = targets.get(usize::from(layer)).map_or(0, |t| t.0);
        Ok((row < count).then_some((layer, row)))
    }

    /// Entry `i`'s rank, for ordering: its fid isn't checked (only a candidate's is).
    pub(crate) fn rank(&self, i: usize, targets: &Targets<'a, C>) -> Result<Option<f32>, Error> {
        if self.place(i, targets)?.is_none() {
            return Ok(None);
        }
        self.cols[3].f4(i).map(Some)
    }

    /// Entry `i`'s (layer, row, PLACE_KINDS kind, rank, name kind), its fid checked against its
    /// row's.
    pub(crate) fn fields(&self, i: usize, targets: &Targets<'a, C>) -> Result<Checked<Fields>, Error> {
        let Some((layer, row)) = self.place(i, targets)? else {
            return Ok(Checked::Missing);
        };
        let Some(fid) = targets.get(usize::from(layer)).and_then(|t| t.1.as_ref()) else {
            return Ok(Checked::Missing);
        };
        if fid.uint(row)? != self.fid(i)? {
            self.by_row.failed.store(true, Ordering::Relaxed);
            return Ok(Checked::Mismatch);
        }
        let kind = self.cols[2].uint(i)? as usize;
        Ok(Checked::Found((
            layer,
            row as i32,
            self.kinds.get(kind).copied().flatten().unwrap_or(0),
            self.cols[3].f4(i)?,
            self.cols[4].uint(i)? as u8,
        )))
    }
}
