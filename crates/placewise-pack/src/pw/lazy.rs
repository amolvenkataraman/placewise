//! [`Lazy`]: a compressed section decoded a frame at a time, on first use, and kept.
//!
//! What a reader holds instead of a big section decoded whole when it reads a few elements of it
//! at a time: a names table's strings, of which a lookup around one city reads a few frames
//! (docs/pack-format.md, "Opening"). Each frame is decoded once and kept for the pack's
//! lifetime, so a process that ends up reading all of them holds what decoding the section whole
//! would have, and decodes each frame once as that would.

use std::sync::{Arc, Mutex, OnceLock};

use sha2::{Digest, Sha256};

use crate::error::Error;
use crate::pw::codec::{Decoders, undelta_planes};
use crate::pw::format::Section;
use crate::pw::reader::ReadStats;
use crate::source::Shared;

/// A compressed section of a pack held in place (a memory map, a buffer), decoded a frame at a
/// time. Cheap to clone: clones share the frames decoded.
#[derive(Clone)]
pub struct Lazy(Arc<Inner>);

struct Inner {
    section: Section,
    /// the stored bytes of every frame: `stored[f.offset - base..]` is frame f's
    stored: Shared,
    base: u64,
    verify: bool,
    decoders: Arc<Decoders>,
    stats: Arc<Mutex<ReadStats>>,
    frames: Vec<OnceLock<Box<[u8]>>>,
    /// per frame, for reads up to a NUL: the bytes after its last NUL up to the first NUL past its
    /// end (a string that starts in it and ends in a later frame), when one was read
    runs: Vec<OnceLock<Box<[u8]>>>,
    error: Mutex<Option<Error>>,
}

impl Lazy {
    /// Section `section` of a pack whose frames all lie in `stored`, which starts at file offset
    /// `base`; None when they don't (or the section isn't framed).
    pub(crate) fn new(
        section: &Section,
        stored: Shared,
        base: u64,
        verify: bool,
        decoders: Arc<Decoders>,
        stats: Arc<Mutex<ReadStats>>,
    ) -> Option<Self> {
        let inside = section
            .frames
            .iter()
            .all(|f| f.offset >= base && f.offset - base + u64::from(f.length) <= stored.len() as u64);
        if section.frame_bytes == 0 || section.frames.is_empty() || !inside {
            return None;
        }
        let n = section.frames.len();
        Some(Self(Arc::new(Inner {
            section: section.clone(),
            stored,
            base,
            verify,
            decoders,
            stats,
            frames: (0..n).map(|_| OnceLock::new()).collect(),
            runs: (0..n).map(|_| OnceLock::new()).collect(),
            error: Mutex::new(None),
        })))
    }

    /// Raw length in bytes.
    pub fn len(&self) -> usize {
        self.0.section.raw_length as usize
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    fn frame_bytes(&self) -> usize {
        self.0.section.frame_bytes as usize
    }

    /// Frame k, decoded on first use.
    fn frame(&self, k: usize) -> Result<&[u8], Error> {
        if let Some(f) = self.0.frames[k].get() {
            return Ok(f);
        }
        let decoded = self.decode(k)?.into_boxed_slice();
        Ok(self.0.frames[k].get_or_init(|| decoded))
    }

    fn decode(&self, k: usize) -> Result<Vec<u8>, Error> {
        let s = &self.0.section;
        let f = &s.frames[k];
        let at = (f.offset - self.0.base) as usize;
        let stored = &self.0.stored.bytes()[at..at + f.length as usize];
        if self.0.verify && Sha256::digest(stored)[..f.hash.len()] != f.hash[..] {
            return Err(Error::Integrity(format!(
                "{}: frame {k}: sha256 mismatch (corrupt or modified)",
                s.name
            )));
        }
        let mut out = self.0.decoders.decode(stored, s.frame_raw_len(k))?;
        if s.codec.delta() {
            out = undelta_planes(&out, s.ty.element_size());
        }
        let mut st = self.0.stats.lock().unwrap_or_else(|e| e.into_inner());
        st.frames_decoded += 1;
        st.decoded_bytes += out.len() as u64;
        Ok(out)
    }

    /// Keep the first error, for [`Lazy::take_error`].
    fn failed(&self, e: Error) {
        let mut slot = self.0.error.lock().unwrap_or_else(|e| e.into_inner());
        if slot.is_none() {
            *slot = Some(e);
        }
    }

    /// The first read that failed since the last call, if any.
    pub fn take_error(&self) -> Option<Error> {
        self.0.error.lock().unwrap_or_else(|e| e.into_inner()).take()
    }

    /// Raw bytes `start..start + len`, which must lie in one frame (an element of an array whose
    /// frames hold whole elements); empty when they can't be read (the error kept,
    /// [`Lazy::take_error`]).
    pub fn get(&self, start: usize, len: usize) -> &[u8] {
        let fb = self.frame_bytes();
        let (k, at) = (start / fb, start % fb);
        if start + len > self.len() || at + len > fb {
            self.failed(Error::Format(format!(
                "{}: bytes {start}..{} are not in one frame",
                self.0.section.name,
                start + len
            )));
            return &[];
        }
        match self.frame(k) {
            Ok(f) => &f[at..at + len],
            Err(e) => {
                self.failed(e);
                &[]
            }
        }
    }

    /// The bytes from `start` up to the next NUL (or the end), decoding the frames they lie in;
    /// empty when they can't be read (the error kept, [`Lazy::take_error`]).
    pub fn until_nul(&self, start: usize) -> &[u8] {
        match self.try_until_nul(start) {
            Ok(b) => b,
            Err(e) => {
                self.failed(e);
                &[]
            }
        }
    }

    fn try_until_nul(&self, start: usize) -> Result<&[u8], Error> {
        if start >= self.len() {
            return Err(Error::Format(format!(
                "{}: offset {start} past its {} bytes",
                self.0.section.name,
                self.len()
            )));
        }
        let fb = self.frame_bytes();
        let (k, at) = (start / fb, start % fb);
        let frame = self.frame(k)?;
        if let Some(n) = frame[at..].iter().position(|&b| b == 0) {
            return Ok(&frame[at..at + n]);
        }
        // runs past the frame's end: from the run kept for the frame
        let first = frame.iter().rposition(|&b| b == 0).map_or(0, |i| i + 1);
        let run = match self.0.runs[k].get() {
            Some(r) => r,
            None => {
                let mut run = frame[first..].to_vec();
                for j in k + 1..self.0.frames.len() {
                    let next = self.frame(j)?;
                    match next.iter().position(|&b| b == 0) {
                        Some(n) => {
                            run.extend_from_slice(&next[..n]);
                            break;
                        }
                        None => run.extend_from_slice(next),
                    }
                }
                self.0.runs[k].get_or_init(|| run.into_boxed_slice())
            }
        };
        Ok(&run[at - first..])
    }

    /// Whether `f` holds for every frame's bytes, in order, stopping at the first that fails:
    /// frames not kept yet are decoded for it and dropped, so a check of every element (a
    /// table's, at open) leaves memory as it found it.
    pub fn scan(&self, mut f: impl FnMut(&[u8]) -> bool) -> Result<bool, Error> {
        for k in 0..self.0.frames.len() {
            let ok = match self.0.frames[k].get() {
                Some(kept) => f(kept),
                None => f(&self.decode(k)?),
            };
            if !ok {
                return Ok(false);
            }
        }
        Ok(true)
    }

    /// Every byte, decoding every frame (comparisons, tests).
    pub fn to_vec(&self) -> Result<Vec<u8>, Error> {
        let mut out = Vec::with_capacity(self.len());
        for k in 0..self.0.frames.len() {
            out.extend_from_slice(self.frame(k)?);
        }
        Ok(out)
    }

    /// Bytes decoded and kept so far.
    pub fn kept_bytes(&self) -> usize {
        let frames: usize = self
            .0
            .frames
            .iter()
            .filter_map(OnceLock::get)
            .map(|f| f.len())
            .sum();
        let runs: usize = self
            .0
            .runs
            .iter()
            .filter_map(OnceLock::get)
            .map(|r| r.len())
            .sum();
        frames + runs
    }
}

impl core::fmt::Debug for Lazy {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        write!(
            f,
            "Lazy({}: {} bytes, {} kept)",
            self.0.section.name,
            self.len(),
            self.kept_bytes()
        )
    }
}
