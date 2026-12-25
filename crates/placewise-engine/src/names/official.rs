//! The official names municipal units give the world cities' rows they are linked to: "Buca", not
//! GeoNames' "Buca district".
//!
//! Only the names a unit's row says are the town's (`town_names`: their tags, or "1" for all): a
//! district is often named otherwise than its town ("Mueang Chiang Mai" for Chiang Mai, "Buk-gu,
//! Pohang-si" for Pohang), and such a name would replace a better one. Only names whose language the
//! unit states (`name_<tag>`), never over a curated name (placewise-data `datasets/names`: contested
//! and corrected names), and never a name the town has already, its accents lost: COD-AB's English
//! "Nevsehir" says less than "Nevşehir".

use std::collections::BTreeMap;
use std::sync::Arc;

use placewise_pack::{Container, Error, NameEntry};

use super::{Cand, canonical_tag, replaces};
use crate::catalog::{Catalog, LayerId, Strs};
use crate::consts::{
    ADMIN2_LAYER, ADMIN3_LAYER, ADMIN4_LAYER, CITIES, GEONAMES_FIELD, LIST_SEPARATOR, MUNICIPAL_FIELD,
    TOWN_NAMES_FIELD,
};
use crate::naming::rules::fold;

/// The source of a curated name in the names tables (packbuild.localnames).
const CURATED: &str = "override";
const KIND: &str = "official";
/// The `town_names` of a unit all of whose names are its town's.
const ALL: &str = "1";
/// The levels read, finest first: a town two units give names takes the first one's.
const LEVELS: [&str; 3] = [ADMIN4_LAYER, ADMIN3_LAYER, ADMIN2_LAYER];

/// One layer's names: (tag, the column).
struct Table {
    town_names: Arc<Strs>,
    names: Vec<(String, Arc<Strs>)>,
    sources: Arc<Strs>,
}

/// The names units give rows of the world cities.
pub(super) struct Official {
    tables: Vec<Table>,
    /// cities row -> (table, unit row)
    units: BTreeMap<usize, (usize, usize)>,
}

/// Whether `text` is `better` with its accents lost ("Nevsehir", "Diyarbakir").
fn stripped(text: &str, better: &str) -> bool {
    let plain = |s: &str| fold(s).replace('ı', "i"); // no decomposition has the dotless i
    text.is_ascii() && !better.is_ascii() && plain(text) == plain(better)
}

impl Official {
    /// None for a layer that isn't the world cities, or when no unit names a town.
    pub(super) fn new<C: Container>(cat: &Catalog<C>, id: LayerId) -> Result<Option<Self>, Error> {
        if cat.first(CITIES) != Some(id) {
            return Ok(None);
        }
        let (mut tables, mut links) = (Vec::new(), BTreeMap::new());
        for level in LEVELS {
            for key in cat.layers().filter(|&k| cat.name(k) == level) {
                let Some(town_names) = cat.strs(key, TOWN_NAMES_FIELD)? else {
                    continue;
                };
                let municipal = crate::borders::truthy(cat, key, MUNICIPAL_FIELD)?.unwrap_or_default();
                let towns = cat.strs_or_empty(key, GEONAMES_FIELD)?;
                for (row, town) in towns.iter().enumerate() {
                    if !town_names.get(row).is_empty()
                        && municipal.get(row) == Some(&true)
                        && !town.is_empty()
                    {
                        links.entry(town.to_string()).or_insert((tables.len(), row));
                    }
                }
                let mut names = Vec::new();
                for field in &cat.layer(key)?.meta().fields {
                    let tag = field.name.strip_prefix("name_").map(canonical_tag);
                    if let Some(Ok(tag)) = tag {
                        names.push((tag, cat.strs_or_empty(key, &field.name)?));
                    }
                }
                let sources = cat.strs_or_empty(key, "source")?;
                tables.push(Table {
                    town_names,
                    names,
                    sources,
                });
            }
        }
        if links.is_empty() {
            return Ok(None);
        }
        let ids = cat.strs_or_empty(id, "id")?;
        let rows = ids.iter().enumerate();
        let units = rows
            .filter_map(|(r, id)| links.get(id).map(|&u| (r, u)))
            .collect();
        Ok(Some(Self { tables, units }))
    }

    /// The names `table` has for a row, after the official ones, which take the place of its
    /// display names in their languages.
    pub(super) fn before<'t>(&'t self, row: usize, mut table: Vec<Cand<'t>>) -> Vec<Cand<'t>> {
        let Some(&(t, unit)) = self.units.get(&row) else {
            return table;
        };
        let t = &self.tables[t];
        let mut out = Vec::new();
        let given = t.town_names.get(unit);
        let ours = |tag: &str| {
            let mut tags = given.split(LIST_SEPARATOR).filter_map(|g| canonical_tag(g).ok());
            given == ALL || tags.any(|g| g == tag)
        };
        for (tag, column) in t.names.iter().filter(|(tag, _)| ours(tag)) {
            let text = column.get(unit);
            let curated = |c: &Cand<'_>| c.display && c.entry.source == CURATED;
            if text.is_empty()
                || table.iter().any(|c| curated(c) && replaces(tag, c.entry.tag))
                || table.iter().any(|c| stripped(text, c.entry.text))
            {
                continue;
            }
            for c in table.iter_mut().filter(|c| replaces(tag, c.entry.tag)) {
                c.display = false;
            }
            out.push(Cand {
                entry: NameEntry {
                    text,
                    tag,
                    kind: KIND,
                    source: t.sources.get(unit),
                },
                display: true,
            });
        }
        // the same name again says nothing
        table.retain(|c| {
            let again = |o: &Cand<'_>| o.entry.text == c.entry.text && o.entry.tag == c.entry.tag;
            c.display || !out.iter().any(again)
        });
        out.extend(table);
        out
    }
}

#[cfg(test)]
mod tests {
    use super::stripped;

    #[test]
    fn a_name_without_its_accents_says_nothing_new() {
        assert!(stripped("Nevsehir", "Nevşehir") && stripped("Diyarbakir", "Diyarbakır"));
        assert!(!stripped("Parañaque", "Paranaque") && !stripped("Buca", "Buca district"));
        assert!(!stripped("Kaş", "Kaş") && !stripped("Kas", "Kas") && !stripped("Kars", "Kaş"));
    }
}
