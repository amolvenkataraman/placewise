//! Forward search over a [`Session`]: places by name, and by id.

use placewise_engine::consts::{ADMIN1, DE_FACTO};
use placewise_engine::worldview::Order;
use placewise_pack::{Container, Pack};
use placewise_search::args::{self, Arg};
use placewise_search::entities::{self, Builder, EngineLookups, Lookups, Pick};
use placewise_search::{Answer, Context, Host, Search, Where};
use serde_json::Value;

use crate::error::Error;
use crate::options::{EntityOptions, FindOptions};
use crate::session::Session;

impl<C: Container> Session<C> {
    /// Places `text` names, best first, as `Entity.to_dict()` each (the Python package's
    /// `find`); text written as coordinates answers that point.
    pub fn find(&self, text: &str, opt: &FindOptions) -> Result<Value, Error> {
        self.find_entities(text, opt, &opt.entities)
    }

    /// [`Session::find`], its Entities made as `how` says.
    pub fn find_entities(&self, text: &str, opt: &FindOptions, how: &EntityOptions) -> Result<Value, Error> {
        let host = EngineHost { s: self };
        let packs: Vec<&Pack<C>> = self.packs.iter().map(|p| &**p).collect();
        let search = Search::new(&packs, &self.search, &host)?;
        let ctx = find_context(&search, opt)?;
        let answer = search.find(text, &ctx, opt.limit, opt.prefix)?;
        let found = self.entities(&search, answer, how)?;
        let found = self.with_override_entities(found, text, &ctx, opt.limit);
        self.read_error()?;
        Ok(found)
    }

    /// The place with placewise id `ident` (`[]` when no pack has it), as `[Entity.to_dict()]`. An
    /// id a release retired answers its successor, with `redirected_from` the id asked for
    /// (docs/pack-format.md, "Retired ids"); one retired with no successor answers `[]`.
    pub fn get(&self, ident: &str) -> Result<Value, Error> {
        self.get_entity(ident, &EntityOptions::default())
    }

    /// [`Session::get`], its Entity made as `how` says.
    pub fn get_entity(&self, ident: &str, how: &EntityOptions) -> Result<Value, Error> {
        let host = EngineHost { s: self };
        let packs: Vec<&Pack<C>> = self.packs.iter().map(|p| &**p).collect();
        let search = Search::new(&packs, &self.search, &host)?;
        let got = search.get(ident)?;
        let ident = got.ident;
        let mut found = self.entities(&search, got.answer, how)?;
        if let Value::Array(a) = &mut found {
            a.truncate(1);
            // a place an add rule gives, unless a rule hides it
            if a.is_empty()
                && !self.search.hidden.contains(&ident)
                && let Some((kind, name, (lat, lon), radius_m)) =
                    self.overrides.as_ref().and_then(|o| o.added(&ident))
            {
                a.push(entities::added(&ident, name, kind, lat, lon, radius_m).to_json());
            }
            if let Some(r) = got.redirect {
                for e in a.iter_mut().filter_map(Value::as_object_mut) {
                    e.insert("redirected_from".into(), Value::String(r.from.clone()));
                }
            }
        }
        self.read_error()?;
        Ok(found)
    }

    /// The Entities of a search's answer, built by the core (`placewise_search::entities`) as the
    /// Python package builds them, with the session's override rules.
    fn entities(&self, search: &Search<'_, C>, answer: Answer, how: &EntityOptions) -> Result<Value, Error> {
        let order = self.order_entries(&how.worldview)?;
        let prefs = placewise_engine::names::Prefs::parse(&how.languages, &how.regions)?;
        let rules = self.overrides.as_ref();
        let lookups = EngineLookups {
            engine: &self.engine,
            settings: &self.settings,
            prefs: &prefs,
            overrides: rules,
            rules_read_parks: entities::rules_read_parks(rules),
        };
        let renames = entities::renames(rules);
        let languages = vec![format!("{prefs:?}")];
        let b = Builder {
            engine: &self.engine,
            contexts: &self.contexts,
            lookups: &lookups,
            renames: &renames,
            order: &order,
            languages: &languages,
            prefs: &prefs,
            geometry: how.geometry,
        };
        let found = match answer {
            Answer::Point(lat, lon) => {
                let view: Vec<String> = order.clone();
                let seen = lookups.seen(&[lat], &[lon], &view, true)?;
                let seen = seen.into_iter().next().unwrap_or_default();
                vec![b.point(lat, lon, &seen)?]
            }
            Answer::Found(f) => {
                let picks: Vec<Pick> = f.pool.iter().map(Pick::from).collect();
                b.entities(search, &picks, &f.scores, &f.groups)?
            }
        };
        Ok(Value::Array(found.iter().map(|e| e.to_json()).collect()))
    }
}

/// The caller's context of a find, checked and normalised as the Python package's
/// `Search.context` does it (`placewise_search::args`), with its messages.
fn find_context<C: Container>(search: &Search<'_, C>, opt: &FindOptions) -> Result<Context, Error> {
    let texts = |items: &[String]| items.iter().map(|t| Arg::text(t)).collect::<Vec<_>>();
    let countries = args::countries_of(&texts(&opt.countries))?;
    let admin1 = args::admin1_of(&texts(&opt.admin1), &countries)?;
    let kinds = if opt.kinds.is_empty() {
        None
    } else {
        Some(args::kinds_of(&texts(&opt.kinds))?)
    };
    if opt.radius_km.is_some_and(|r| opt.near.is_none() || r < 0.0) {
        return Err("radius_km needs near=(lat, lon) and can't be negative".into());
    }
    if let Some((lat, lon)) = opt.near {
        placewise_search::coords::validate(lat, lon)?;
    }
    if let Some([s, w, n, e]) = opt.bbox {
        placewise_search::coords::validate(s, w)?;
        placewise_search::coords::validate(n, e)?;
        if s > n {
            return Err("bbox south is north of its north".into());
        }
    }
    let within = match &opt.within {
        Some(w) => Some(search.within(w)?),
        None => None,
    };
    Ok(Context {
        countries,
        admin1,
        near: opt.near,
        radius_km: opt.radius_km,
        bbox: opt.bbox,
        within,
        kinds,
        strict: opt.strict,
        languages: opt.languages.clone(),
    })
}

/// What search asks of the application, answered by the session's own engine: where points are
/// (de facto country and admin1). What a text names comes from the core's reference tables (the
/// trait's defaults); override rules are not in the core yet, so they answer nothing.
struct EngineHost<'s, C: Container> {
    s: &'s Session<C>,
}

impl<C: Container> Host for EngineHost<'_, C> {
    fn locate(&self, lat: &[f64], lon: &[f64]) -> Result<Vec<Where>, placewise_search::Error> {
        let e = &self.s.engine;
        if e.admin.worldviews.is_none() || lat.is_empty() {
            return Ok(vec![(None, None); lat.len()]);
        }
        let order = Order::new(&[DE_FACTO]);
        let a = e.admin_answer(&order, lat, lon)?;
        let codes = match e.catalog.first(ADMIN1) {
            Some(id) => Some(e.catalog.strs_or_empty(id, "code")?),
            None => None,
        };
        let text = |s: &str| (!s.is_empty()).then(|| s.to_string());
        Ok((0..lat.len())
            .map(|i| {
                let country = text(e.admin.iso2_of_view(&a, i));
                let admin1 = match (&codes, usize::try_from(a.aidx[i])) {
                    (Some(c), Ok(row)) => text(c.get(row)),
                    _ => None,
                };
                (country, admin1)
            })
            .collect())
    }

    fn override_ids(
        &self,
        raw: &str,
        country: Option<&str>,
        near: Option<(f64, f64)>,
    ) -> Result<Vec<String>, placewise_search::Error> {
        Ok(self
            .s
            .overrides
            .as_ref()
            .map_or_else(Vec::new, |o| o.resolve_name(raw, country, near)))
    }
}
