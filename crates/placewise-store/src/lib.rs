//! placewise pack store: verifying, installing and locating packs (#8).
//!
//! It has no network code: an application supplies the fetcher. It stands alone, depending on no
//! other placewise crate.

#![forbid(unsafe_code)]
