//! placewise forward search, name to place (docs/search.md): the Rust port of `placewise.search`
//! (#7).
//!
//! A query is read ([`Query`]), candidates are gathered from every pack's name index
//! ([`PackIndex`]: exact, prefix and trigram fuzzy matching), ranked under the text's and the
//! caller's [`Context`] ([`rank`]), merged across packs ([`dedupe`]) and answered as groups of
//! candidates ([`Found`]), from which the application builds its results. What a text names and
//! where a point is come from the application through [`Host`].
//!
//! Like `placewise-pack`, the crate reads packs through their `Container`, needs no filesystem,
//! network or threads, takes transcendentals from `libm`, and orders every result totally (ties
//! by prior, then by pack, key and row), so it answers the same on every platform.
//!
//! ```
//! # use placewise_pack::{DirContainer, MemFiles, Pack};
//! # use placewise_search::{Answer, Context, NoHost, Search, SearchData};
//! # fn run(files: MemFiles) -> Result<(), placewise_search::Error> {
//! let pack = Pack::open(DirContainer::open(files)?)?;
//! let packs = [&pack];
//! let data = SearchData::new(packs.len(), Default::default(), None);
//! let search = Search::new(&packs, &data, &NoHost)?;
//! if let Answer::Found(found) = search.find("Toronto", &Context::default(), 10, false)? {
//!     let best = &found.pool[found.groups[0][0]]; // its pack, layer, row, point, radius
//! }
//! # Ok(()) }
//! ```

#![forbid(unsafe_code)]

pub mod args;
mod attach;
pub mod consts;
mod context;
pub mod coords;
pub mod dedupe;
pub mod entities;
mod gather;
mod hanfold;
mod host;
mod index;
pub mod keys;
mod languages;
mod query;
pub mod rank;
pub mod reading;
pub mod script;
mod search;
pub mod text;
mod trigram;

pub use context::{Context, text_context};
pub use entities::{Builder, Contexts, EngineLookups, Entity, Lookups, Pick, Rename, Seen, Whereabouts};
pub use host::{CityAlias, Host, NoHost, TablesHost, Where};
pub use index::{Cand, IndexCache, PackIndex};
pub use keys::KeyForm;
pub use languages::Languages;
pub use placewise_engine as engine;
pub use placewise_pack as pack;
pub use query::{Query, Reading, code_like};
pub use search::{Answer, CitiesLayer, Found, Got, Search, SearchData, Within};
pub use trigram::edit_distance;

/// Why a search failed.
#[derive(Debug)]
pub enum Error {
    /// Reading a pack failed.
    Pack(placewise_pack::Error),
    /// A bad argument (an empty query, a `within=` that names nothing).
    Value(String),
    /// No such place (`get` of a malformed geo: URI).
    Key(String),
    /// The host failed; its own error is the application's to keep.
    Host(String),
}

impl From<placewise_pack::Error> for Error {
    fn from(e: placewise_pack::Error) -> Self {
        Self::Pack(e)
    }
}

impl core::fmt::Display for Error {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        match self {
            Self::Pack(e) => write!(f, "{e}"),
            Self::Value(m) | Self::Key(m) | Self::Host(m) => f.write_str(m),
        }
    }
}

impl std::error::Error for Error {}
