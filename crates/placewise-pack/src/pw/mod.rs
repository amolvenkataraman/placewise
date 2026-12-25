//! Pack schema 3 (docs/pack-format.md, "Schema 3"): one range-readable file per pack.
//!
//! [`Pw`] reads one over any [`crate::ByteSource`] (a memory map, a buffer, a `&'static [u8]`,
//! HTTP Range through [`crate::RangeSource`]) and is a [`crate::Container`], so every layer,
//! the engine and search read it exactly as they read a schema-2 directory. [`lookup`] answers a
//! lookup with range reads only, fetching a few frames instead of whole sections.
//!
//! The writer is `placewise-packwrite` (it links C zstd, so it stays off the wasm path).

pub mod codec;
pub mod format;
mod lazy;
pub mod lookup;
mod reader;

pub use lazy::Lazy;

pub use reader::{
    DEFAULT_FRAME_CACHE, DEFAULT_HEAD_GUESS, DEFAULT_PREFETCH_LIMIT, INFLATED_FROM, INSTALLED_FRAME_CACHE,
    Options, Pw, ReadStats, section_name,
};

/// Bytes kept 64-byte aligned, so a pack compiled into a program reads its raw sections in place
/// (`include_bytes!` alone guarantees no alignment; a misaligned pack still reads, copying the
/// raw sections it touches). [`include_pw!`](crate::include_pw) makes one.
#[repr(C, align(64))]
pub struct Aligned<B: ?Sized>(pub B);

impl Pw<&'static [u8]> {
    /// Open a pack compiled into the program (a bundled `world-admin`, #16), from
    /// [`include_pw!`](crate::include_pw). Nothing is copied; compressed frames are decoded on
    /// first touch into a cache of [`INSTALLED_FRAME_CACHE`] bytes.
    pub fn open_static(bytes: &'static [u8]) -> Result<Self, crate::Error> {
        Self::open_with(
            bytes,
            Options {
                frame_cache_bytes: INSTALLED_FRAME_CACHE,
                ..Options::default()
            },
        )
    }
}

/// A `.pw` file compiled into the program, 64-byte aligned, as `&'static [u8]` for
/// [`Pw::open_static`]:
///
/// ```ignore
/// let pack = Pack::open(Pw::open_static(placewise_pack::include_pw!("world-admin.pw"))?)?;
/// ```
#[macro_export]
macro_rules! include_pw {
    ($path:expr) => {{
        static PACK: &$crate::pw::Aligned<[u8]> = &$crate::pw::Aligned(*include_bytes!($path));
        &PACK.0
    }};
}

#[cfg(test)]
mod tests {
    #[test]
    fn included_bytes_are_aligned() {
        let bytes: &'static [u8] = crate::include_pw!("mod.rs");
        assert_eq!(bytes.as_ptr() as usize % 64, 0);
        assert_eq!(bytes, include_bytes!("mod.rs"));
    }
}
