//! Packs on demand: which packs to fetch for the countries a batch of points is in and the kinds
//! a search asks for, and which installed packs a reader opens beside the base pack.
//!
//! An `index-v3.json` release is resolved by the pack resolver ([`crate::resolver`]): its regional
//! packs (`jpn-postal`, `western-europe`, `world-names-de`) are found by what they say they hold,
//! never by a list of names. An `index.json` (schemas 1 and 2) is planned as it always was
//! ([`crate::resolve::plan`]).

use std::collections::{BTreeMap, BTreeSet};
use std::path::PathBuf;

use serde_json::Value;

use crate::consts::{
    COVERS_WORLD, KIND_BASE, KIND_COUNTRY, KIND_NAMES, KIND_NOTABLE, KIND_PARKS, KIND_POSTAL, KIND_TOWNS,
    KIND_WATER,
};
use crate::pwfile::manifest;
use crate::resolve::{Want, plan};
use crate::resolver::{DOWNLOAD, KEEP, Preferences, Region, ResolveError};
use crate::{Coverage, Error, Index, Store, version_key};

/// The kinds of regional pack a reader answers from. Not `admin` (world-admin stands in for the
/// base pack, never beside it).
const READABLE: [&str; 7] = [
    KIND_COUNTRY,
    KIND_PARKS,
    KIND_WATER,
    KIND_NOTABLE,
    KIND_POSTAL,
    KIND_TOWNS,
    KIND_NAMES,
];

/// [`Want`], with what only an `index-v3.json` can answer.
#[derive(Clone, Copy, Debug)]
pub struct Needs<'a> {
    /// The countries, kinds and share-alike choice. `usable` limits an `index.json` only: an
    /// `index-v3.json` pack's kind says whether a reader can use it.
    pub want: Want<'a>,
    /// BCP-47 tags and `local`: the names packs wanted follow from them, not from `kinds`.
    pub languages: &'a [String],
    /// The operator's per-region languages (`IN-TN` -> `ta`, `en`).
    pub region_languages: &'a [(String, Vec<String>)],
    /// The data release in use, named by the release (`data.pin`) or by the version of the base
    /// pack open, which an index may list from an earlier release than its own; None: the newest
    /// installed version of the index's base pack.
    pub release: Option<&'a str>,
}

/// The packs to fetch.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Needed {
    /// In install order, each after what it requires.
    pub packs: Vec<String>,
    /// The release in use, when it isn't the index's: `packs` would add answers, but packs of two
    /// releases aren't used together, so none of them may be fetched before an update.
    pub held: Option<String>,
}

/// The packs to fetch for `needs`, against what's `installed` (every version, oldest first). With
/// an `index-v3.json`, a pack installed at another release than the one in use is fetched again
/// at that one; the base pack never is (it is installed on first use, not on demand).
pub fn needed(
    index: &Index,
    installed: &BTreeMap<String, Vec<String>>,
    needs: &Needs<'_>,
) -> Result<Needed, ResolveError> {
    let want = &needs.want;
    let Some(release) = index.version.as_deref() else {
        return Ok(Needed {
            packs: plan(index, &installed.keys().cloned().collect(), want),
            held: None,
        });
    };
    let base = index
        .entries()
        .iter()
        .filter(|e| e.coverage.kind == KIND_BASE)
        .filter_map(|e| installed.get(&e.name)?.last())
        .max_by_key(|v| version_key(v));
    // the release in use is named by its base pack's version, which this index may list from an
    // earlier release than its own
    let current = index
        .entries()
        .iter()
        .find(|e| e.coverage.kind == KIND_BASE)
        .map_or(release, |e| e.version.as_str());
    let in_use = needs.release.or(base.map(String::as_str)).unwrap_or(current);
    let regions = if want.everywhere {
        vec![Region::Code(COVERS_WORLD.into())]
    } else {
        want.countries.iter().cloned().map(Region::Code).collect()
    };
    // the base pack is always of the set: names packs and others name it as their target
    let kinds: BTreeSet<&str> = want.kinds.iter().map(String::as_str).chain([KIND_BASE]).collect();
    let preferences = Preferences {
        languages: needs.languages.to_vec(),
        regions,
        kinds: kinds.into_iter().map(str::to_owned).collect(),
        region_languages: needs.region_languages.to_vec(),
        share_alike: want.share_alike,
        ..Preferences::default()
    };
    let have: BTreeMap<String, String> = installed
        .iter()
        .filter_map(|(name, versions)| {
            let listed = index.get(name).map_or(release, |e| e.version.as_str());
            let v = versions.iter().find(|v| *v == listed).or(versions.last())?;
            Some((name.clone(), v.clone()))
        })
        .collect();
    // a pin names the release, a reader its base pack's version: either is this index's set
    let held = in_use != current && in_use != release;
    let packs: Vec<String> = index
        .resolve(&preferences, &have, true)?
        .packs
        .into_iter()
        .filter(|c| c.kind != KIND_BASE)
        // held: what an older release has still answers, so only what's missing is worth a word
        .filter(|c| {
            if held {
                c.action == DOWNLOAD
            } else {
                c.action != KEEP
            }
        })
        .map(|c| c.name)
        .collect();
    Ok(Needed {
        held: (held && !packs.is_empty()).then(|| in_use.to_owned()),
        packs,
    })
}

impl Store {
    /// The installed schema-3 packs of the set whose base pack is at `version` a reader opens
    /// beside the base pack, besides those it knows by name (`known`): location packs, then the
    /// names packs whose targets are installed too, each by name. Share-alike ones only with
    /// `share_alike`. With `pin` (`data.pin`, whose release's base pack is the one open) the set
    /// is that release's ([`Store::pinned`]), else every pack at the pin; without, the cached
    /// index's when its base pack is at `version` (each pack at the version it lists, which may be
    /// an earlier release's), else every pack at `version`.
    pub fn regional(
        &self,
        version: &str,
        known: &BTreeSet<String>,
        share_alike: bool,
        pin: Option<&str>,
    ) -> Result<Vec<PathBuf>, Error> {
        let installed = self.installed()?;
        let (listed, otherwise) = match pin {
            Some(release) => (self.pinned(release), release),
            None => (self.set_of(version), version),
        };
        let wanted = |name: &str| listed.get(name).map_or(otherwise, String::as_str);
        let has = |name: &str| {
            installed
                .get(name)
                .is_some_and(|vs| vs.iter().any(|v| v == wanted(name)))
        };
        let (mut location, mut names) = (Vec::new(), Vec::new());
        for name in installed.keys().filter(|n| has(n) && !known.contains(*n)) {
            let path = self.layout.pack_file(name, wanted(name))?;
            if !path.is_file() {
                continue; // a directory: schemas 1 and 2 have no regional packs
            }
            let found = manifest(&path).map_err(|e| Error::io(path.display(), e))?;
            let Value::Object(found) = found else {
                continue;
            };
            let cov = Coverage::from_manifest(name, &found, 0)
                .map_err(|e| Error::Integrity(format!("{}: {e}", path.display())))?;
            if !READABLE.contains(&cov.kind.as_str()) || (cov.share_alike && !share_alike) {
                continue;
            }
            if cov.kind != KIND_NAMES {
                location.push(path);
            } else if cov.requires.iter().all(|r| has(r)) {
                names.push(path);
            }
        }
        location.append(&mut names);
        Ok(location)
    }

    /// Each pack's version in the cached index-v3 whose base pack is at `version`; empty when
    /// there is no such index (none cached, another release's, or unreadable: the reader then
    /// opens one release's packs, as before).
    fn set_of(&self, version: &str) -> BTreeMap<String, String> {
        self.cached_set(|index| {
            index
                .entries()
                .iter()
                .any(|e| e.coverage.kind == KIND_BASE && e.version == version)
        })
    }

    /// Each pack's version in data release `release` (`data.pin`), each at the release it was
    /// published in, which may be an earlier one: the set [`Store::cache_index`] kept when it cached
    /// that release's index-v3, which a newer release's index doesn't replace, else what the cached
    /// index lists when it is that release's (a cache written before sets were kept). Empty when
    /// neither is had: every pack of the release is then taken to be at `release` itself.
    pub fn pinned(&self, release: &str) -> BTreeMap<String, String> {
        let kept = self
            .layout
            .release_set(release)
            .ok()
            .and_then(|path| std::fs::read(path).ok())
            .and_then(|data| serde_json::from_slice(&data).ok());
        kept.unwrap_or_else(|| self.cached_set(|index| index.version.as_deref() == Some(release)))
    }

    /// Each pack's version in the cached index-v3, when `ours` accepts it.
    fn cached_set(&self, ours: impl Fn(&Index) -> bool) -> BTreeMap<String, String> {
        let path = self.layout.index();
        let Ok(data) = std::fs::read(&path) else {
            return BTreeMap::new();
        };
        let source = crate::url::location(&path.to_string_lossy());
        let Ok(index) = Index::parse(&data, &source) else {
            return BTreeMap::new();
        };
        if index.version.is_none() || !ours(&index) {
            return BTreeMap::new();
        }
        index
            .entries()
            .iter()
            .map(|e| (e.name.clone(), e.version.clone()))
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    const RELEASE: &str = "2026.12";

    fn index() -> Index {
        let pack = |kind: &str, covers: &[&str], requires: &[&str], langs: &[&str]| {
            let languages: serde_json::Map<String, Value> =
                langs.iter().map(|l| ((*l).to_owned(), json!(9))).collect();
            json!({"url": "x.pw", "sha256": "0".repeat(64), "size_bytes": 1, "kind": kind,
                   "covers": covers, "requires": requires, "languages": languages})
        };
        let doc = json!({"schema": 3, "version": RELEASE, "packs": {
            "world": pack("base", &["*"], &[], &["en"]),
            "jpn": pack("country", &["JP"], &[], &[]),
            "jpn-postal": pack("postal", &["JP"], &[], &[]),
            "world-postal": pack("postal", &["AU", "NR"], &[], &[]),
            "usa": pack("country", &["US"], &[], &[]),
            "usa-zip": pack("postal", &["US"], &["usa"], &[]),
            "rus-sa": pack("country", &["RU"], &["world"], &[]),
            "world-names-de": pack("names", &["JP", "US"], &["world"], &["de", "de-CH"]),
            "jpn-names-de": pack("names", &["JP"], &["jpn"], &["de"]),
        }});
        Index::parse(doc.to_string().as_bytes(), "file:///r/index-v3.json").unwrap()
    }

    /// What's needed in `countries` for `kinds` and `languages`, with `installed` (name, version).
    fn ask(
        countries: &[&str],
        kinds: &[&str],
        languages: &[&str],
        installed: &[(&str, &str)],
        release: Option<&str>,
    ) -> (Vec<String>, Option<String>) {
        let set = |v: &[&str]| v.iter().map(|s| (*s).to_owned()).collect::<BTreeSet<_>>();
        let (countries, kinds) = (set(countries), set(kinds));
        let languages: Vec<String> = languages.iter().map(|s| (*s).to_owned()).collect();
        let mut have: BTreeMap<String, Vec<String>> = BTreeMap::new();
        for (name, version) in installed {
            have.entry((*name).to_owned())
                .or_default()
                .push((*version).to_owned());
        }
        let needs = Needs {
            want: Want {
                countries: &countries,
                kinds: &kinds,
                usable: None,
                everywhere: false,
                share_alike: false,
            },
            languages: &languages,
            region_languages: &[],
            release,
        };
        let found = needed(&index(), &have, &needs).unwrap();
        (found.packs, found.held)
    }

    #[test]
    fn regions_pools_and_requirements() {
        let world = [("world", RELEASE)];
        let postal = |c: &[&str]| ask(c, &["postal"], &["local"], &world, None).0;
        assert_eq!(postal(&["JP"]), ["jpn-postal"]);
        assert_eq!(postal(&["NR", "JP"]), ["jpn-postal", "world-postal"]);
        assert_eq!(postal(&["US"]), ["usa", "usa-zip"]);
        assert_eq!(postal(&["TV"]), Vec::<String>::new());
        assert_eq!(postal(&[]), Vec::<String>::new());
        // opt-in only, and the base pack is never fetched on demand
        assert_eq!(ask(&["RU"], &["country"], &[], &[], None).0, Vec::<String>::new());
    }

    #[test]
    fn names_packs_by_language_for_the_packs_wanted() {
        let world = [("world", RELEASE)];
        let names = |kinds: &[&str], langs: &[&str]| ask(&["JP"], kinds, langs, &world, None).0;
        assert_eq!(names(&[], &["local"]), Vec::<String>::new());
        assert_eq!(names(&[], &["local", "de"]), ["world-names-de"]);
        assert_eq!(
            names(&["country"], &["de"]),
            ["jpn", "jpn-names-de", "world-names-de"]
        );
    }

    #[test]
    fn a_release_listing_packs_of_an_earlier_one() {
        let pack = |kind: &str, covers: &[&str], version: &str| {
            json!({"path": format!("{version}/{kind}-{version}.pw"), "version": version,
                   "sha256": "0".repeat(64), "size_bytes": 1, "kind": kind, "covers": covers})
        };
        let doc = json!({"schema": 3, "version": "2026.12.2", "packs": {
            "world": pack("base", &["*"], "2026.12.1"),
            "jpn": pack("country", &["JP"], "2026.12.1"),
            "jpn-postal": pack("postal", &["JP"], "2026.12.2"),
        }});
        let index = Index::parse(doc.to_string().as_bytes(), "file:///m/2026.12.2/index-v3.json").unwrap();
        let installed: BTreeMap<String, Vec<String>> = [
            ("world".to_owned(), vec!["2026.12.1".to_owned()]),
            ("jpn".to_owned(), vec!["2026.12.1".to_owned()]),
        ]
        .into();
        let (countries, kinds) = (
            BTreeSet::from(["JP".to_owned()]),
            BTreeSet::from(["country".to_owned(), "postal".to_owned()]),
        );
        let needs = Needs {
            want: Want {
                countries: &countries,
                kinds: &kinds,
                usable: None,
                everywhere: false,
                share_alike: false,
            },
            languages: &[],
            region_languages: &[],
            release: None,
        };
        // the world and jpn of 2026.12.1 are this release's: only the new pack is fetched, and the
        // set isn't held back as an older release's
        let found = needed(&index, &installed, &needs).unwrap();
        assert_eq!((found.packs, found.held), (vec!["jpn-postal".to_owned()], None));
        // the set in use named by the release (data.pin) or by the base pack open is this one;
        // another release's is held
        for (release, held) in [
            ("2026.12.2", None),
            ("2026.12.1", None),
            ("2026.11.1", Some("2026.11.1".to_owned())),
        ] {
            let found = needed(
                &index,
                &installed,
                &Needs {
                    release: Some(release),
                    ..needs
                },
            )
            .unwrap();
            assert_eq!(
                (found.packs, found.held),
                (vec!["jpn-postal".to_owned()], held),
                "{release}"
            );
        }
        // each from its own release's directory on the mirror the index was read from
        assert_eq!(
            index.get("world").unwrap().url,
            "file:///m/2026.12.1/base-2026.12.1.pw"
        );
        assert_eq!(
            index.get("jpn-postal").unwrap().url,
            "file:///m/2026.12.2/postal-2026.12.2.pw"
        );
    }

    #[test]
    fn one_release_at_a_time() {
        let old = [("world", "2026.11.1"), ("jpn", "2026.11.1")];
        let held = Some("2026.11.1".to_owned());
        let wanted = &["country", "postal"];
        // only what is missing altogether is worth an update
        assert_eq!(
            ask(&["JP"], wanted, &[], &old, None),
            (vec!["jpn-postal".into()], held.clone())
        );
        assert_eq!(ask(&["JP"], &["country"], &[], &old, None), (vec![], None));
        // a caller with the older world open, though the new one is installed
        let both = [old[0], ("world", RELEASE), old[1]];
        assert_eq!(ask(&["JP"], wanted, &[], &both, held.as_deref()).1, held);
        // updated: the pack left behind comes again, at the release in use
        assert_eq!(
            ask(&["JP"], wanted, &[], &both, None),
            (vec!["jpn".into(), "jpn-postal".into()], None)
        );
    }
}
