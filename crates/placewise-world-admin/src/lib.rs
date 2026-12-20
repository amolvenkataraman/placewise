//! placewise's `world-admin` pack, compiled in: the world's countries and admin-1 units, with
//! their outlines, named in 12 languages and each place's own.
//!
//! ```ignore
//! use placewise::{Geocoder, LookupOptions, pack::pw::Pw};
//!
//! let geo = Geocoder::new([Pw::open_static(placewise_world_admin::PACK)?])?;
//! let here = geo.lookup(45.42, -75.70, &LookupOptions::default().languages(["en"]))?;
//! ```
//!
//! Whoever shows this data credits its sources: [`ATTRIBUTION`], or [`SOURCES_JSON`] as records.

#![no_std]
#![forbid(unsafe_code)]

/// Kept 64-byte aligned, so the pack's raw sections are read in place.
#[repr(C, align(64))]
struct Aligned<B: ?Sized>(B);

// fetched, not in git: uv run python -m packbuild.world_admin_crate fetch
static ALIGNED: &Aligned<[u8]> = &Aligned(*include_bytes!("../data/world-admin.pw"));

/// The pack: a schema-3 `.pw` file, for `placewise::pack::pw::Pw::open_static`.
pub static PACK: &[u8] = &ALIGNED.0;

/// The data release the pack is from ("2026.12").
pub const VERSION: &str = include_str!("../data/VERSION");

/// The pack's SHA-256, in lowercase hex.
pub const SHA256: &str = include_str!("../data/SHA256");

/// What an application that shows the pack's data shows with it: each source's credit line,
/// licence and notices (Markdown).
pub const ATTRIBUTION: &str = include_str!("../data/ATTRIBUTION.md");

/// The same by source id, as JSON: `{"geonames": {"title", "url", "licence", "licence_url"?,
/// "credit", "notice"?}}`, as the release's `index-v3.json` has them.
pub const SOURCES_JSON: &str = include_str!("../data/sources.json");

#[cfg(test)]
mod tests {
    #[test]
    fn the_pack_is_aligned_and_named() {
        assert_eq!(super::PACK.as_ptr() as usize % 64, 0);
        assert!(super::PACK.len() > 1_000_000);
        assert_eq!(super::SHA256.len(), 64);
        assert!(super::ATTRIBUTION.contains("GeoNames") && super::SOURCES_JSON.contains("\"geonames\""));
        assert!(env!("CARGO_PKG_VERSION").starts_with(super::VERSION));
    }
}
