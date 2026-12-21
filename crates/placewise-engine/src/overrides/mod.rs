//! Override rules: rules that beat the data, in layers data < repo < app < local (the port of
//! `placewise.overrides`, docs/overrides.md), so every client applies the same rules.
//!
//! Rules apply from the lowest layer to the highest, file order within a layer, so a higher
//! layer, or a later rule in the same layer, has the last word. Tune rules are merged knob by knob
//! and applied once at the end. Every field a rule changes is cited in the answer's `sources` as
//! "override:<origin>" ("repo:aliases.toml#1", "local:overrides.toml#3", "app#2").
//!
//! Answers are rewritten in `Result.to_dict()` form ([`Overrides::apply`]), as the Python package
//! and the wasm session write them. The crate reads no files: a GeoJSON area's polygons come with
//! the rules ([`Shapes`]), read by the caller.

pub mod area;
pub mod document;
mod handlers;
pub mod index;
pub mod names;
pub mod over_area;
pub mod repo;
pub mod retired;
pub mod rules;
pub mod state;

use std::cmp::Reverse;
use std::collections::{BTreeMap, BTreeSet, BinaryHeap};
use std::sync::Arc;

use placewise_pack::{Ordered, Redirect};
use serde_json::{Value, json};

use self::area::Outline;
use self::index::{Mentioned, RuleIndex};
use self::rules::{Layer, Rule};
use self::state::{State, tag};
use crate::results::label::Composed;

/// One rule with where it came from.
#[derive(Debug, Clone, PartialEq)]
pub struct Entry {
    pub rule: Rule,
    pub layer: Layer,
    /// "<layer>:<file>#<n>", cited in answers; None for a rule built without one.
    pub origin: Option<String>,
    /// The directory a rule file's relative GeoJSON paths resolve against, as the caller has it.
    pub base_dir: Option<String>,
}

/// GeoJSON areas' polygons by (base directory, path as written): read, or why they couldn't be.
pub type Shapes = BTreeMap<(Option<String>, String), Result<Arc<Vec<Outline>>, String>>;

/// A GeoJSON area that couldn't be read, met while applying a rule.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Unreadable {
    pub path: String,
    pub base_dir: Option<String>,
    pub message: String,
}

impl core::fmt::Display for Unreadable {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        write!(f, "{}: {}", self.path, self.message)
    }
}

/// An applied answer: the rewritten `Result` dict, the origin of the last rule that changed a
/// name (None: none did), and whether a label rule set the label text.
#[derive(Debug, Clone, PartialEq)]
pub struct Applied {
    pub result: Value,
    pub names_changed: Option<String>,
    pub label_set: bool,
}

impl Applied {
    /// Recompose the label after a rule renamed something it shows (unless a label rule set the
    /// label): `compose(result)` gives the label and its parts; a changed label is cited to the renaming rule.
    pub fn relabel(&mut self, compose: impl FnOnce(&Value) -> Composed) {
        let Some(origin) = self.names_changed.as_deref() else {
            return;
        };
        if self.label_set {
            return;
        }
        let label = compose(&self.result);
        if self.result.get("label").and_then(Value::as_str) != Some(label.text.as_str())
            && let Some(m) = self.result.as_object_mut()
        {
            m.insert("label".into(), json!(label.text));
            let parts = crate::results::json::label_parts_json(&label);
            m.insert("label_parts".into(), parts);
            let sources = m.entry("sources").or_insert_with(|| json!({}));
            if let Some(s) = sources.as_object_mut() {
                s.insert("label".into(), json!(tag(Some(origin))));
            }
        }
    }
}

/// The rules of every layer, in the order they apply.
#[derive(Debug, Default)]
pub struct Overrides {
    entries: Vec<Entry>,
    shapes: Shapes,
    index: RuleIndex,
    tune_by_id: BTreeMap<String, Vec<usize>>,
    tune_by_kind: BTreeMap<String, Vec<usize>>,
    /// Per entry, the retired ids it named ([`Overrides::redirected`]); empty until then.
    redirects: Vec<Vec<Redirect>>,
}

/// Rules apply runs as handlers (alias rules only affect search, tune rules are merged).
fn handled(rule: &Rule) -> bool {
    !matches!(rule, Rule::Alias { .. } | Rule::Tune { .. })
}

impl Overrides {
    /// The engine over `entries` (sorted by layer, stably: file and rule order survive) and the
    /// GeoJSON areas' polygons.
    pub fn new(mut entries: Vec<Entry>, shapes: Shapes) -> Self {
        entries.sort_by_key(|e| e.layer);
        let mut out = Overrides {
            entries,
            shapes,
            ..Default::default()
        };
        let rules: Vec<(&Rule, Option<&str>)> = out
            .entries
            .iter()
            .map(|e| (&e.rule, e.origin.as_deref()))
            .collect();
        let geo = |i: usize, path: &str| -> Option<Vec<[f64; 4]>> {
            let key = (out.entries[i].base_dir.clone(), path.to_string());
            let found = out.shapes.get(&key)?.as_ref().ok()?;
            Some(found.iter().map(|o| o.bbox).collect())
        };
        let index = RuleIndex::new(&rules, handled, &geo);
        out.index = index;
        for (i, e) in out.entries.iter().enumerate() {
            if let Rule::Tune { id, kind, .. } = &e.rule {
                match (id, kind) {
                    (Some(id), _) => out.tune_by_id.entry(id.clone()).or_default().push(i),
                    (None, Some(k)) => out.tune_by_kind.entry(k.clone()).or_default().push(i),
                    _ => {}
                }
            }
        }
        out
    }

    /// The engine over parsed documents: (layer, document, origin to cite, base directory).
    pub fn from_documents(
        docs: &[(Layer, Ordered, Option<String>, Option<String>)],
        shapes: Shapes,
    ) -> Result<Self, String> {
        let mut entries = Vec::new();
        for (layer, doc, origin, base_dir) in docs {
            for (rule, origin) in document::parse_document(doc, origin.as_deref())? {
                entries.push(Entry {
                    rule,
                    layer: *layer,
                    origin,
                    base_dir: base_dir.clone(),
                });
            }
        }
        Ok(Self::new(entries, shapes))
    }

    /// The rules in the order they apply.
    pub fn entries(&self) -> &[Entry] {
        &self.entries
    }

    /// These rules with every id a release retired replaced by its successor, as `resolve` (the
    /// open packs' tables, `placewise_pack::retired::resolve`) says: a rule written for data
    /// 2026.11.1's `lgd:state:29` applies to `iso:IN-KA`. [`Overrides::explain`] lists what each
    /// rule had redirected.
    pub fn redirected(self, resolve: impl Fn(&str) -> Option<Redirect>) -> Self {
        let Overrides {
            mut entries, shapes, ..
        } = self;
        let redirects: Vec<Vec<Redirect>> = entries.iter_mut().map(|e| e.rule.redirect(&resolve)).collect();
        let mut out = Self::new(entries, shapes); // already in order: the stable sort keeps it
        if redirects.iter().any(|r| !r.is_empty()) {
            out.redirects = redirects;
        }
        out
    }

    /// The retired ids rule `i` named, and what they are now.
    pub fn redirects(&self, i: usize) -> &[Redirect] {
        self.redirects.get(i).map_or(&[], Vec::as_slice)
    }

    /// The GeoJSON paths (with their base directory) the rules name, each once.
    pub fn geojson_paths(entries: &[Entry]) -> BTreeSet<(Option<String>, String)> {
        let mut out = BTreeSet::new();
        for e in entries {
            for p in geojson_of(&e.rule) {
                out.insert((e.base_dir.clone(), p.to_string()));
            }
        }
        out
    }

    fn shapes(&self, base_dir: Option<&str>, path: &str) -> Result<Arc<Vec<Outline>>, String> {
        match self.shapes.get(&(base_dir.map(str::to_string), path.to_string())) {
            Some(Ok(o)) => Ok(o.clone()),
            Some(Err(e)) => Err(e.clone()),
            None => Err(format!("{path}: GeoJSON not given")),
        }
    }

    /// Give a GeoJSON area's polygons after the engine was made (a file that turned up later).
    pub fn set_shapes(
        &mut self,
        base_dir: Option<String>,
        path: String,
        outlines: Result<Arc<Vec<Outline>>, String>,
    ) {
        self.shapes.insert((base_dir, path), outlines);
    }

    /// The answer `result` (a `Result.to_dict()`) at (lat, lon) with every rule applied.
    pub fn apply(&self, result: &Value, lat: f64, lon: f64) -> Result<Applied, Unreadable> {
        let first = self.index.candidates(&Mentioned::of(result), lat, lon);
        self.run(result, lat, lon, first, true)
    }

    /// [`apply`](Self::apply) running every rule in order, without the index: what the index
    /// must agree with.
    pub fn apply_every(&self, result: &Value, lat: f64, lon: f64) -> Result<Applied, Unreadable> {
        self.run(result, lat, lon, self.index.everything().to_vec(), false)
    }

    fn run(
        &self,
        result: &Value,
        lat: f64,
        lon: f64,
        first: Vec<usize>,
        follow: bool,
    ) -> Result<Applied, Unreadable> {
        let mut state = State::new(result);
        let mut queued: BTreeSet<usize> = first.iter().copied().collect();
        let mut queue: BinaryHeap<Reverse<usize>> = first.into_iter().map(Reverse).collect();
        while let Some(Reverse(i)) = queue.pop() {
            self.handle(&self.entries[i], &mut state, lat, lon)?;
            if !follow {
                continue;
            }
            for &k in &self.index.followers[i] {
                if queued.insert(k) {
                    queue.push(Reverse(k));
                }
            }
        }
        self.apply_tuning(&mut state);
        let (names_changed, label_set) = (state.names_changed.clone(), state.label_set);
        Ok(Applied {
            result: state.finish(result),
            names_changed,
            label_set,
        })
    }

    /// Whether `apply` can change any answer (some rule other than an alias).
    pub fn changes_answers(&self) -> bool {
        self.entries.iter().any(|e| !matches!(e.rule, Rule::Alias { .. }))
    }

    /// Merged tune knobs for rules aimed exactly at an id or a kind: {knob: value}.
    pub fn tuning(&self, id: Option<&str>, kind: Option<&str>) -> Vec<(&'static str, Value)> {
        let mut out: Vec<(&'static str, Value)> = Vec::new();
        for e in &self.entries {
            let Rule::Tune {
                id: rid,
                kind: rkind,
                knobs,
            } = &e.rule
            else {
                continue;
            };
            let hit = (id.is_some() && rid.as_deref() == id) || (kind.is_some() && rkind.as_deref() == kind);
            if hit {
                for (k, v) in knobs {
                    out.retain(|(o, _)| o != k);
                    out.push((k, v.clone()));
                }
            }
        }
        out
    }

    /// Every rule in the order it applies: {"layer", "type", "origin", "rule"}, and "redirected"
    /// ([{"from", "to", "note"}]) for a rule that named a retired id.
    pub fn explain(&self) -> Vec<Value> {
        self.entries
            .iter()
            .enumerate()
            .map(|(i, e)| {
                let mut out = json!({
                    "layer": e.layer.as_str(),
                    "type": e.rule.type_name(),
                    "origin": e.origin,
                    "rule": e.rule.to_json(),
                });
                if !self.redirects(i).is_empty() {
                    out["redirected"] = retired::redirects_json(self.redirects(i));
                }
                out
            })
            .collect()
    }
}

fn geojson_of(rule: &Rule) -> Vec<&str> {
    use self::area::Area::GeoJson;
    let mut out = Vec::new();
    match rule {
        Rule::Label {
            within: GeoJson(p), ..
        } => out.push(p.as_str()),
        Rule::City {
            within: Some(GeoJson(p)),
            ..
        }
        | Rule::Add {
            within: Some(GeoJson(p)),
            ..
        } => {
            out.push(p.as_str());
        }
        Rule::Region { polygon: Some(p), .. } => out.push(p.as_str()),
        _ => {}
    }
    out
}

#[cfg(test)]
mod tests;
