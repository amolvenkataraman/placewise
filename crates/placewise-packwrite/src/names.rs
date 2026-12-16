//! Checks of the names tables a pack is written with (docs/pack-format.md, "Names tables"), so a
//! malformed table fails the build rather than a reader.

use std::collections::{BTreeMap, BTreeSet};

use placewise_pack::pw::format::SectionType;
use placewise_pack::{Dtype, NAME_KINDS, NamesMeta};
use serde_json::Value;

use crate::{Input, WriteError, err};

const FENCE: usize = 4096;
const PARTS: [&str; 9] = [
    "start",
    "region",
    "fid",
    "fid.fence",
    "tag",
    "text",
    "kind",
    "source",
    "strings",
];

fn le<const N: usize>(data: &[u8]) -> impl Iterator<Item = [u8; N]> + '_ {
    data.chunks_exact(N).map(|c| c.try_into().expect("N bytes"))
}

struct Sections<'a> {
    layer: &'a str,
    by: BTreeMap<&'a str, &'a Input>,
}

impl<'a> Sections<'a> {
    fn get(&self, part: &str, dtype: Option<Dtype>) -> Result<&'a Input, WriteError> {
        let i = self
            .by
            .get(part)
            .ok_or_else(|| err(format!("{}/names/{part}: missing", self.layer)))?;
        let ok = match dtype {
            Some(d) => i.ty == SectionType::Array(d) && i.shape.len() == 1,
            None => i.ty == SectionType::Utf8,
        };
        if !ok {
            return Err(err(format!("{}/names/{part}: wrong dtype or shape", self.layer)));
        }
        Ok(i)
    }

    fn fail(&self, m: impl std::fmt::Display) -> WriteError {
        err(format!("{}/names: {m}", self.layer))
    }
}

/// The (layer, part) of a names-table section `<layer>/names/<part>`, None for any other section,
/// the worldview tables' `worldview/names/*` included (docs/pack-format.md, "Worldview tables").
pub(crate) fn table_section(name: &str) -> Option<(&str, &str)> {
    name.split_once("/names/")
        .filter(|(layer, _)| !layer.contains('/') && *layer != "worldview")
}

/// Check every names table of a pack being written against its manifest.
pub(crate) fn check(manifest: &Value, inputs: &[Input]) -> Result<(), WriteError> {
    let mut by_layer: BTreeMap<&str, BTreeMap<&str, &Input>> = BTreeMap::new();
    for i in inputs {
        if let Some((layer, part)) = table_section(&i.name) {
            by_layer.entry(layer).or_default().insert(part, i);
        }
    }
    let meta = NamesMeta::parse(manifest).map_err(|e| err(e.to_string()))?;
    let Some(meta) = meta else {
        if let Some(layer) = by_layer.keys().next() {
            return Err(err(format!(
                "{layer}/names: tables without a manifest `names` object"
            )));
        }
        return Ok(());
    };
    if !meta
        .kinds
        .iter()
        .map(String::as_str)
        .eq(NAME_KINDS.iter().copied())
    {
        return Err(err(format!("manifest names.kinds must be {NAME_KINDS:?}")));
    }
    if meta.tags.windows(2).any(|w| w[0] >= w[1]) {
        return Err(err("manifest names.tags must be ascending and distinct"));
    }
    if meta.regions.first().map(String::as_str) != Some("") {
        return Err(err("manifest names.regions must start with \"\""));
    }
    let declared: BTreeSet<&str> = meta.layers.keys().map(String::as_str).collect();
    let found: BTreeSet<&str> = by_layer.keys().copied().collect();
    if declared != found {
        return Err(err(format!(
            "manifest names.layers {declared:?} but tables for {found:?}"
        )));
    }
    let layers = manifest.get("layers").and_then(Value::as_object);
    let mut counts = vec![0u64; meta.tags.len()];
    for (layer, by) in by_layer {
        let s = Sections { layer, by };
        if let Some(extra) = s.by.keys().find(|p| !PARTS.contains(p)) {
            return Err(s.fail(format!("unknown section {extra:?}")));
        }
        let tag: Vec<u16> = le::<2>(&s.get("tag", Some(Dtype::U2))?.data)
            .map(u16::from_le_bytes)
            .collect();
        let e = tag.len();
        let text: Vec<u32> = le::<4>(&s.get("text", Some(Dtype::U4))?.data)
            .map(u32::from_le_bytes)
            .collect();
        let kind = &s.get("kind", Some(Dtype::U1))?.data;
        let source = &s.get("source", Some(Dtype::U1))?.data;
        let strings = &s.get("strings", None)?.data;
        if text.len() != e || kind.len() != e || source.len() != e {
            return Err(s.fail("tag, text, kind and source differ in length"));
        }
        if meta.layers[layer] != e as u64 {
            return Err(s.fail(format!("{e} entries, the manifest says {}", meta.layers[layer])));
        }
        if strings.first() != Some(&0) || strings.last() != Some(&0) {
            return Err(s.fail("strings must start and end with NUL"));
        }
        for (k, &t) in tag.iter().enumerate() {
            let t = usize::from(t);
            if t >= meta.tags.len() {
                return Err(s.fail(format!("entry {k}: tag {t} outside names.tags")));
            }
            counts[t] += 1;
            if usize::from(kind[k]) >= meta.kinds.len() || usize::from(source[k]) >= meta.sources.len() {
                return Err(s.fail(format!("entry {k}: kind or source outside the manifest's")));
            }
            let at = text[k] as usize;
            if at == 0 || at >= strings.len() || strings[at - 1] != 0 || strings[at] == 0 {
                return Err(s.fail(format!("entry {k}: text offset {at} is not a name's start")));
            }
        }
        let text_of = |k: usize| {
            let at = text[k] as usize;
            let end = at + strings[at..].iter().position(|&b| b == 0).unwrap_or(0);
            &strings[at..end]
        };
        // each feature: tags ascending, a (tag, text) once
        let check_run = |r: std::ops::Range<usize>, what: &dyn Fn() -> String| {
            let mut seen = BTreeSet::new();
            for k in r.clone() {
                if k > r.start && tag[k] < tag[k - 1] {
                    return Err(s.fail(format!("{}: entries not grouped by ascending tag", what())));
                }
                if !seen.insert((tag[k], text_of(k))) {
                    return Err(s.fail(format!("{}: a (tag, text) twice", what())));
                }
            }
            Ok(())
        };
        if meta.is_names_pack() {
            if !meta.targets.contains_key(layer) {
                return Err(s.fail("a names pack's layer missing from `targets`"));
            }
            if s.by.contains_key("start") || s.by.contains_key("region") {
                return Err(s.fail("a names pack's table has no start or region"));
            }
            let fid: Vec<u64> = le::<8>(&s.get("fid", Some(Dtype::U8))?.data)
                .map(u64::from_le_bytes)
                .collect();
            let fence: Vec<u64> = le::<8>(&s.get("fid.fence", Some(Dtype::U8))?.data)
                .map(u64::from_le_bytes)
                .collect();
            if fid.len() != e || fid.windows(2).any(|w| w[0] > w[1]) {
                return Err(s.fail("fid must have one ascending value per entry"));
            }
            let want: Vec<u64> = fid.iter().step_by(FENCE).copied().collect();
            if fence != want {
                return Err(s.fail("fid.fence is not every 4,096th fid"));
            }
            let mut a = 0;
            while a < e {
                let b = a + fid[a..].partition_point(|&x| x == fid[a]);
                check_run(a..b, &|| format!("fid {:#x}", fid[a]))?;
                a = b;
            }
        } else {
            let n = layers
                .and_then(|l| l.get(layer))
                .and_then(|m| m.get("count"))
                .and_then(Value::as_u64)
                .ok_or_else(|| s.fail("not a layer of the manifest"))? as usize;
            if s.by.contains_key("fid") || s.by.contains_key("fid.fence") {
                return Err(s.fail("a location pack's table is keyed by start, not fid"));
            }
            let start: Vec<u32> = le::<4>(&s.get("start", Some(Dtype::U4))?.data)
                .map(u32::from_le_bytes)
                .collect();
            let region = &s.get("region", Some(Dtype::U2))?.data;
            if start.len() != n + 1 || region.len() != 2 * n {
                return Err(s.fail(format!("start must be ({},) and region ({n},)", n + 1)));
            }
            if start[0] != 0
                || start.last().copied() != Some(e as u32)
                || start.windows(2).any(|w| w[0] > w[1])
            {
                return Err(s.fail("start must ascend from 0 to the entry count"));
            }
            if le::<2>(region).any(|r| usize::from(u16::from_le_bytes(r)) >= meta.regions.len()) {
                return Err(s.fail("a region outside names.regions"));
            }
            for r in 0..n {
                check_run(start[r] as usize..start[r + 1] as usize, &|| format!("row {r}"))?;
            }
        }
    }
    let languages = manifest.get("languages").and_then(Value::as_object);
    let want: BTreeMap<&str, u64> = meta
        .tags
        .iter()
        .zip(&counts)
        .filter(|&(_, &c)| c > 0)
        .map(|(t, &c)| (t.as_str(), c))
        .collect();
    let have: BTreeMap<&str, u64> = languages
        .map(|m| {
            m.iter()
                .map(|(k, v)| (k.as_str(), v.as_u64().unwrap_or(0)))
                .collect()
        })
        .unwrap_or_default();
    if want != have {
        return Err(err(format!(
            "manifest languages {have:?} but the tables count {want:?}"
        )));
    }
    Ok(())
}
