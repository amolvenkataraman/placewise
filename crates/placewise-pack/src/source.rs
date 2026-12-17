//! Where a pack's bytes come from: [`ByteSource`], and the sources the core provides.
//!
//! - in memory: `[u8]`, `Vec<u8>`, `Box<[u8]>` and `&'static [u8]` (a pack compiled into an app);
//! - ranged reads: [`RangeSource`] over any [`RangeFetch`] (HTTP Range, an app's own fetcher),
//!   fetching aligned blocks on demand and keeping them;
//! - files: a memory map, implemented by the crates that may open files (`placewise-py`,
//!   `placewise-store`), never here.
//!
//! Every read borrows from the source when it can (a map, a buffer, one cached block) and copies
//! only when it must (a read spanning two cached blocks).

use core::fmt;
use std::borrow::Cow;
use std::sync::OnceLock;

/// A read past the end of a [`ByteSource`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct OutOfRange {
    /// First byte asked for.
    pub offset: u64,
    /// Number of bytes asked for.
    pub len: usize,
    /// Size of the source.
    pub size: u64,
}

impl fmt::Display for OutOfRange {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            f,
            "read of {} bytes at {} is past the end ({} bytes)",
            self.len, self.offset, self.size
        )
    }
}

impl core::error::Error for OutOfRange {}

/// Why a read failed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ReadError {
    /// Past the end of the source.
    OutOfRange(OutOfRange),
    /// The fetcher behind a ranged source failed (its message).
    Fetch(String),
}

impl fmt::Display for ReadError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::OutOfRange(e) => e.fmt(f),
            Self::Fetch(msg) => write!(f, "fetch failed: {msg}"),
        }
    }
}

impl core::error::Error for ReadError {}

impl From<OutOfRange> for ReadError {
    fn from(e: OutOfRange) -> Self {
        Self::OutOfRange(e)
    }
}

/// Bytes held by a shared owner (a memory map, a decoded section): cheap to clone, alive as long as
/// any clone is, and never copied. What lets a reader keep a section it reads whole (a layer's
/// string table) without a copy of its own: from a memory-mapped file, the page cache's pages,
/// shared by every process mapping the pack.
#[derive(Clone)]
pub struct Shared {
    owner: std::sync::Arc<dyn AsRef<[u8]> + Send + Sync>,
    start: usize,
    end: usize,
}

impl Shared {
    /// Bytes `start..end` of `owner`; None when they are not all inside it.
    pub fn new(
        owner: std::sync::Arc<dyn AsRef<[u8]> + Send + Sync>,
        start: usize,
        end: usize,
    ) -> Option<Self> {
        (start <= end && end <= (*owner).as_ref().len()).then_some(Self { owner, start, end })
    }

    pub fn bytes(&self) -> &[u8] {
        &(*self.owner).as_ref()[self.start..self.end]
    }

    pub fn len(&self) -> usize {
        self.end - self.start
    }

    pub fn is_empty(&self) -> bool {
        self.start == self.end
    }
}

impl core::fmt::Debug for Shared {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        write!(f, "Shared({} bytes)", self.len())
    }
}

/// Random-access bytes: a whole pack, one file of a pack directory, or a ranged view of either.
pub trait ByteSource {
    /// Total size in bytes.
    fn size(&self) -> u64;

    /// `len` bytes starting at `offset`: borrowed from the source where it holds them in one
    /// piece, else copied.
    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, ReadError>;

    /// `len` bytes at `offset` held by a shared owner, when the source holds them so (a memory
    /// map); None when it can only borrow or copy them ([`ByteSource::bytes`]).
    fn shared(&self, offset: u64, len: usize) -> Option<Shared> {
        let _ = (offset, len);
        None
    }

    /// Whether the source holds every byte in place (in memory or memory-mapped), so
    /// [`ByteSource::bytes`] borrows any range without fetching or copying it. False for a range
    /// reader, which fetches what it is asked for.
    fn in_place(&self) -> bool {
        false
    }

    /// A hint that these `(offset, len)` ranges are about to be read, so a ranged source can fetch
    /// them together. Sources that hold every byte ignore it.
    fn prefetch(&self, ranges: &[(u64, usize)]) -> Result<(), ReadError> {
        let _ = ranges;
        Ok(())
    }

    /// A hint that these `(offset, len)` ranges won't be read again soon (compressed frames the
    /// reader has decoded and keeps decoded), so a memory map can drop their pages from the
    /// process's resident set. Sources that own their bytes ignore it.
    fn release(&self, ranges: &[(u64, usize)]) {
        let _ = ranges;
    }
}

fn slice_range(size: u64, offset: u64, len: usize) -> Result<core::ops::Range<usize>, OutOfRange> {
    let out = OutOfRange { offset, len, size };
    let start = usize::try_from(offset).map_err(|_| out)?;
    let end = start.checked_add(len).ok_or(out)?;
    if end as u64 > size {
        return Err(out);
    }
    Ok(start..end)
}

impl ByteSource for [u8] {
    fn size(&self) -> u64 {
        self.len() as u64
    }

    fn in_place(&self) -> bool {
        true
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, ReadError> {
        let range = slice_range(self.size(), offset, len)?;
        Ok(Cow::Borrowed(&self[range]))
    }
}

impl<T: ByteSource + ?Sized> ByteSource for &T {
    fn size(&self) -> u64 {
        (**self).size()
    }

    fn shared(&self, offset: u64, len: usize) -> Option<Shared> {
        (**self).shared(offset, len)
    }

    fn in_place(&self) -> bool {
        (**self).in_place()
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, ReadError> {
        (**self).bytes(offset, len)
    }

    fn prefetch(&self, ranges: &[(u64, usize)]) -> Result<(), ReadError> {
        (**self).prefetch(ranges)
    }

    fn release(&self, ranges: &[(u64, usize)]) {
        (**self).release(ranges);
    }
}

impl<T: ByteSource + ?Sized> ByteSource for Box<T> {
    fn size(&self) -> u64 {
        (**self).size()
    }

    fn shared(&self, offset: u64, len: usize) -> Option<Shared> {
        (**self).shared(offset, len)
    }

    fn in_place(&self) -> bool {
        (**self).in_place()
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, ReadError> {
        (**self).bytes(offset, len)
    }

    fn prefetch(&self, ranges: &[(u64, usize)]) -> Result<(), ReadError> {
        (**self).prefetch(ranges)
    }

    fn release(&self, ranges: &[(u64, usize)]) {
        (**self).release(ranges);
    }
}

impl ByteSource for Vec<u8> {
    fn size(&self) -> u64 {
        self.as_slice().size()
    }

    fn in_place(&self) -> bool {
        true
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, ReadError> {
        self.as_slice().bytes(offset, len)
    }
}

/// What a [`RangeSource`] reads through: anything that can fetch a byte range (HTTP Range
/// requests, a mobile app's own downloader, a file read without a map).
pub trait RangeFetch {
    /// Total size in bytes (known up front: the index lists every pack's size).
    fn size(&self) -> u64;

    /// Exactly `len` bytes at `offset`, or an error message.
    fn fetch(&self, offset: u64, len: usize) -> Result<Vec<u8>, String>;
}

/// A [`ByteSource`] over a [`RangeFetch`]: reads are rounded out to aligned blocks, the blocks
/// missing are fetched in one request per contiguous run, and every block fetched is kept.
///
/// Kept blocks are never evicted (a bounded cache comes with schema 3's frame cache).
pub struct RangeSource<F> {
    fetch: F,
    size: u64,
    block: usize,
    blocks: Vec<OnceLock<Box<[u8]>>>,
}

impl<F: RangeFetch> RangeSource<F> {
    /// Default block size: 16 KiB, as for schema 3's raw sections (docs/pack-format.md, "Schema 3").
    pub const BLOCK: usize = 16 * 1024;

    /// A source reading `fetch` in blocks of [`Self::BLOCK`].
    pub fn new(fetch: F) -> Self {
        Self::with_block(fetch, Self::BLOCK)
    }

    /// A source reading `fetch` in blocks of `block` bytes (at least 1).
    pub fn with_block(fetch: F, block: usize) -> Self {
        let block = block.max(1);
        let size = fetch.size();
        let count = usize::try_from(size.div_ceil(block as u64)).unwrap_or(usize::MAX);
        Self {
            fetch,
            size,
            block,
            blocks: (0..count).map(|_| OnceLock::new()).collect(),
        }
    }

    /// The fetcher it reads through.
    pub fn fetcher(&self) -> &F {
        &self.fetch
    }

    /// Bytes fetched so far.
    pub fn fetched_bytes(&self) -> u64 {
        self.blocks
            .iter()
            .filter_map(OnceLock::get)
            .map(|b| b.len() as u64)
            .sum()
    }

    fn block_range(&self, offset: u64, len: usize) -> Option<core::ops::RangeInclusive<usize>> {
        if len == 0 {
            return None;
        }
        let first = (offset / self.block as u64) as usize;
        let last = ((offset + len as u64 - 1) / self.block as u64) as usize;
        Some(first..=last)
    }

    /// Fetch the missing blocks among `wanted` (ascending), one request per contiguous run.
    fn fill(&self, wanted: impl Iterator<Item = usize>) -> Result<(), ReadError> {
        let mut run: Option<(usize, usize)> = None;
        for b in wanted.chain(core::iter::once(usize::MAX)) {
            let missing = b != usize::MAX && self.blocks[b].get().is_none();
            match run {
                Some((s, e)) if missing && b == e + 1 => run = Some((s, b)),
                _ => {
                    if let Some((s, e)) = run.take() {
                        self.fetch_run(s, e)?;
                    }
                    if missing {
                        run = Some((b, b));
                    }
                }
            }
        }
        Ok(())
    }

    fn fetch_run(&self, first: usize, last: usize) -> Result<(), ReadError> {
        let start = first as u64 * self.block as u64;
        let end = ((last as u64 + 1) * self.block as u64).min(self.size);
        let len = (end - start) as usize;
        let data = self.fetch.fetch(start, len).map_err(ReadError::Fetch)?;
        if data.len() != len {
            return Err(ReadError::Fetch(format!(
                "asked for {len} bytes at {start}, got {}",
                data.len()
            )));
        }
        for (k, chunk) in data.chunks(self.block).enumerate() {
            // another reader may have filled it meanwhile: the same bytes, keep theirs
            let _ = self.blocks[first + k].set(chunk.into());
        }
        Ok(())
    }

    fn cached(&self, b: usize) -> &[u8] {
        self.blocks[b].get().map_or(&[], |x| x)
    }
}

impl<F: RangeFetch> ByteSource for RangeSource<F> {
    fn size(&self) -> u64 {
        self.size
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, ReadError> {
        slice_range(self.size, offset, len)?;
        let Some(blocks) = self.block_range(offset, len) else {
            return Ok(Cow::Borrowed(&[]));
        };
        self.fill(blocks.clone())?;
        let skip = (offset % self.block as u64) as usize;
        if blocks.start() == blocks.end() {
            return Ok(Cow::Borrowed(&self.cached(*blocks.start())[skip..skip + len]));
        }
        let mut out = Vec::with_capacity(len);
        for b in blocks {
            out.extend_from_slice(self.cached(b));
        }
        Ok(Cow::Owned(out[skip..skip + len].to_vec()))
    }

    fn prefetch(&self, ranges: &[(u64, usize)]) -> Result<(), ReadError> {
        let mut wanted: Vec<usize> = ranges
            .iter()
            .filter(|(o, l)| slice_range(self.size, *o, *l).is_ok())
            .filter_map(|&(o, l)| self.block_range(o, l))
            .flatten()
            .collect();
        wanted.sort_unstable();
        wanted.dedup();
        self.fill(wanted.into_iter())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Mutex;

    #[test]
    fn reads_within_bounds() {
        let data: &[u8] = b"placewise";
        assert_eq!(data.size(), 9);
        assert_eq!(&*data.bytes(5, 4).unwrap(), b"wise");
        assert_eq!(&*data.bytes(9, 0).unwrap(), b"");
    }

    #[test]
    fn refuses_reads_past_the_end() {
        let data = b"placewise".to_vec();
        let err = data.bytes(6, 4).unwrap_err();
        assert_eq!(
            err,
            ReadError::OutOfRange(OutOfRange {
                offset: 6,
                len: 4,
                size: 9
            })
        );
        assert!(data.bytes(u64::MAX, 1).is_err());
        assert!(data.bytes(1, usize::MAX).is_err());
    }

    #[test]
    fn static_bytes_are_a_source() {
        static PACK: &[u8] = b"PWPK";
        fn magic(src: impl ByteSource) -> [u8; 4] {
            (*src.bytes(0, 4).unwrap()).try_into().unwrap()
        }
        assert_eq!(&magic(PACK), b"PWPK");
    }

    /// A fetcher over a buffer that records every request.
    struct Recorder {
        data: Vec<u8>,
        asked: Mutex<Vec<(u64, usize)>>,
    }

    impl RangeFetch for Recorder {
        fn size(&self) -> u64 {
            self.data.len() as u64
        }

        fn fetch(&self, offset: u64, len: usize) -> Result<Vec<u8>, String> {
            self.asked.lock().unwrap().push((offset, len));
            Ok(self.data[offset as usize..offset as usize + len].to_vec())
        }
    }

    fn recorder() -> Recorder {
        Recorder {
            data: (0..100u8).collect(),
            asked: Mutex::new(Vec::new()),
        }
    }

    #[test]
    fn range_source_fetches_blocks_once_and_coalesces() {
        let src = RangeSource::with_block(recorder(), 10);
        assert_eq!(src.size(), 100);
        assert_eq!(&*src.bytes(12, 5).unwrap(), &[12, 13, 14, 15, 16]);
        assert!(matches!(src.bytes(13, 2).unwrap(), Cow::Borrowed(_)));
        // spans blocks 1 (cached), 2 and 3 (fetched together), then copies
        let read = src.bytes(15, 20).unwrap();
        assert!(matches!(read, Cow::Owned(_)));
        assert_eq!(&*read, &(15..35).collect::<Vec<u8>>()[..]);
        src.prefetch(&[(90, 10), (60, 5), (500, 1)]).unwrap();
        assert_eq!(&*src.bytes(95, 5).unwrap(), &[95, 96, 97, 98, 99]);
        let asked = src.fetch.asked.lock().unwrap().clone();
        assert_eq!(asked, vec![(10, 10), (20, 20), (60, 10), (90, 10)]);
        assert_eq!(src.fetched_bytes(), 50);
        assert!(src.bytes(95, 6).is_err());
    }

    #[test]
    fn range_source_reports_fetch_failures() {
        struct Broken;
        impl RangeFetch for Broken {
            fn size(&self) -> u64 {
                10
            }
            fn fetch(&self, _: u64, _: usize) -> Result<Vec<u8>, String> {
                Err("offline".into())
            }
        }
        let src = RangeSource::new(Broken);
        assert_eq!(src.bytes(0, 1).unwrap_err(), ReadError::Fetch("offline".into()));
    }
}
