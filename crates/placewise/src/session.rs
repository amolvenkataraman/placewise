//! A [`Session`]: the engine and search over a set of packs, answering as JSON.
//!
//! Every binding answers through it, and the canonical corpus (docs/determinism.md) runs on it on
//! every platform, so they can't drift. It needs no filesystem, threads or network: packs come
//! as any [`Container`], read through the application's own byte sources.
//!
//! The JSON follows `placewise.model.Result.to_dict()` (label, time zone, every field's place,
//! sources, matches, nearby entries, disputed), override rules applied. Places are the engine's
//! makers' (`Place.to_dict()`), with the layer row each is made from.

use std::collections::BTreeSet;
use std::sync::Arc;

use placewise_engine::consts::CITIES;
use placewise_engine::naming::Tables;
use placewise_engine::results::Settings;
use placewise_engine::worldview::{Order, order_entries};
use placewise_engine::{Engine, world_first};
use placewise_pack::{Container, DirContainer, Pack, PackFiles};
use placewise_search::entities::Contexts;
use placewise_search::{CitiesLayer, SearchData};
use serde_json::{Value, json};

use crate::error::Error;
use crate::options::default_settings;

type Packs<C> = Vec<Arc<Pack<C>>>;

/// The engine and search over a set of packs: the world pack first, wherever it was given
/// ([`world_first`]), the others in the order given.
pub struct Session<C: Container> {
    pub(crate) packs: Packs<C>,
    pub(crate) engine: Engine<C>,
    pub(crate) settings: Settings,
    pub(crate) search: SearchData,
    /// Override rules (docs/overrides.md), applied to every answer and read by search.
    pub(crate) overrides: Option<placewise_engine::overrides::Overrides>,
    /// points' contexts for Entities, cached
    pub(crate) contexts: Contexts,
    /// Whether the rules start with the repo layer the core embeds (as the Python package's
    /// `repo_dir`); on unless [`Session::set_repo_layer`] turns it off.
    pub(crate) repo_layer: bool,
    /// The documents and GeoJSON areas (JSON) last given to [`Session::set_overrides`].
    pub(crate) given: (String, String),
}

fn open_all<C: Container>(packs: Vec<C>) -> Result<Packs<C>, Error> {
    Ok(packs
        .into_iter()
        .map(|c| Ok(Arc::new(Pack::open(c)?)))
        .collect::<Result<_, placewise_pack::Error>>()?)
}

impl<F: PackFiles> Session<DirContainer<F>> {
    /// Open schema-1/2 pack directories (each one pack's files), as [`Session::open`].
    pub fn open_dirs(packs: Vec<F>, country_names: Vec<String>) -> Result<Self, Error> {
        let dirs = packs
            .into_iter()
            .map(DirContainer::open)
            .collect::<Result<_, placewise_pack::Error>>()?;
        Self::open(dirs, country_names)
    }
}

impl<C: Container> Session<C> {
    /// Open `packs`. `country_names`: the countries layer's Place names per row; empty: the
    /// engine's own (the ISO short names, as the Python package has them). The repo layer's
    /// override rules apply from the start ([`Session::set_repo_layer`]).
    pub fn open(packs: Vec<C>, country_names: Vec<String>) -> Result<Self, Error> {
        Self::over(open_all(packs)?, country_names)
    }

    /// A session over the packs named in `order`: this one's, with what they have read and decoded,
    /// and `added` ones, which replace any of the same name. The engine over them is built anew, so
    /// the answers are those of [`Session::open`] over the same packs. Override rules given to this
    /// session aren't carried over ([`Session::set_overrides`]).
    pub fn with_packs(
        &self,
        added: Vec<C>,
        order: &[String],
        country_names: Vec<String>,
    ) -> Result<Self, Error> {
        let added = open_all(added)?;
        let packs = order
            .iter()
            .map(|name| {
                let named = |p: &&Arc<Pack<C>>| p.manifest().name == *name;
                let found = added.iter().find(named).or_else(|| self.packs.iter().find(named));
                found
                    .cloned()
                    .ok_or_else(|| format!("no pack {name:?} is open or added").into())
            })
            .collect::<Result<_, Error>>()?;
        Self::over(packs, country_names)
    }

    fn over(packs: Packs<C>, country_names: Vec<String>) -> Result<Self, Error> {
        if packs.is_empty() {
            return Err("a session needs at least one pack".into());
        }
        let packs = world_first(packs);
        let mut engine = Engine::new(packs.clone(), Tables::default())?;
        engine.country_names = country_names;
        let cities = packs
            .iter()
            .position(|p| p.manifest().layers.iter().any(|l| l == CITIES))
            .map(|pos| CitiesLayer {
                pack: pos as u32,
                layer: CITIES.to_string(),
            });
        let search = SearchData::new(packs.len(), BTreeSet::new(), cities);
        let mut session = Self {
            packs,
            engine,
            settings: default_settings(),
            search,
            overrides: None,
            contexts: Contexts::default(),
            repo_layer: true,
            given: (String::new(), String::new()),
        };
        session.apply_overrides()?;
        Ok(session)
    }

    /// The engine the session answers with.
    pub fn engine(&self) -> &Engine<C> {
        &self.engine
    }

    /// The packs: `[{"name", "version", "layers"}]`.
    pub fn packs(&self) -> Value {
        Value::Array(
            self.packs
                .iter()
                .map(|p| {
                    let m = p.manifest();
                    json!({
                        "name": m.name,
                        "version": m.version,
                        "layers": m.layers.iter().map(String::as_str).collect::<Vec<_>>(),
                    })
                })
                .collect(),
        )
    }

    /// The data version, as Result.data_version has it ("world-2026.11.1+usa-2026.11.1").
    pub fn data_version(&self) -> String {
        let parts: Vec<String> = self
            .packs
            .iter()
            .map(|p| format!("{}-{}", p.manifest().name, p.manifest().version))
            .collect();
        parts.join("+")
    }

    /// A worldview order as the Python package normalises it: "de_facto" and "disputed" as they
    /// are, ISO alpha-3 view codes as their alpha-2, others upper case.
    pub fn order(&self, worldview: &[String]) -> Result<Order, Error> {
        Ok(Order::new(&self.order_entries(worldview)?))
    }

    /// A worldview order's entries as [`Session::order`] normalises them.
    pub fn order_entries(&self, worldview: &[String]) -> Result<Vec<String>, Error> {
        Ok(order_entries(self.engine.admin.worldviews.as_ref(), worldview)?)
    }

    /// The first read that failed inside a query (a range read whose fetch failed), as a failure:
    /// the answers of that query can't be trusted.
    pub fn read_error(&self) -> Result<(), Error> {
        match self.packs.iter().find_map(|p| p.take_read_error()) {
            Some(e) => Err(e.into()),
            None => Ok(()),
        }
    }
}
