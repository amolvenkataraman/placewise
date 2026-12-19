//! What the park rules ([`crate::parks`]) read of the parks' names: which rows have a name that
//! says more than a kind of land ("Open Space": [`Reference::generic_park`]), and the folded
//! names each row goes by, which tell a point park that an outline pack draws too.

use std::collections::{BTreeMap, BTreeSet};

use placewise_pack::{Container, Error};

use crate::catalog::Catalog;
use crate::parks::ParkLayer;
use crate::reference::Reference;
use crate::text::{fold, words};

/// Per park layer (in [`crate::parks::Parks::layers`]' order): whether each row is named, and the
/// (row, id) pairs, sorted by row, of the folded names it goes by: an outline's name and aliases,
/// a point park's name (ids the same for the same folded name; only a point park's names have one,
/// as no other can match).
#[derive(Debug)]
pub struct Names {
    layers: Vec<LayerNames>,
}

#[derive(Debug, Default)]
struct LayerNames {
    named: Vec<bool>,
    rows: Vec<usize>,
    ids: Vec<u32>,
}

fn folded(name: &str) -> String {
    words(&fold(name)).collect::<Vec<_>>().join(" ")
}

impl Names {
    pub fn new<C: Container>(cat: &Catalog<C>, layers: &[ParkLayer]) -> Result<Self, Error> {
        let mut vocab: BTreeMap<String, u32> = BTreeMap::new();
        for l in layers.iter().filter(|l| l.point) {
            let names = cat.strs_or_empty(l.layer, "name")?;
            let distinct: BTreeSet<&str> = (0..names.len()).map(|r| names.get(r)).collect();
            for v in distinct {
                let n = vocab.len() as u32;
                vocab.entry(folded(v)).or_insert(n);
            }
        }
        let layers = layers
            .iter()
            .map(|l| LayerNames::new(cat, l, &vocab))
            .collect::<Result<_, _>>()?;
        Ok(Self { layers })
    }

    /// Whether row `row` of park layer `l` has a name, not a generic one.
    pub fn named(&self, l: usize, row: usize) -> bool {
        self.layers[l].named[row]
    }

    /// The ids of the folded names row `row` of park layer `l` goes by.
    pub fn keys(&self, l: usize, row: usize) -> &[u32] {
        let LayerNames { rows, ids, .. } = &self.layers[l];
        let start = rows.partition_point(|&r| r < row);
        let end = start + rows[start..].partition_point(|&r| r == row);
        &ids[start..end]
    }
}

impl LayerNames {
    fn new<C: Container>(
        cat: &Catalog<C>,
        l: &ParkLayer,
        vocab: &BTreeMap<String, u32>,
    ) -> Result<Self, Error> {
        let names = cat.strs_or_empty(l.layer, "name")?;
        let aliases = if !l.point && cat.has_field(l.layer, "aliases") {
            Some(cat.strs_or_empty(l.layer, "aliases")?)
        } else {
            None
        };
        // names repeat over a park's rows: each text is folded once
        let mut by_name: BTreeMap<&str, (bool, Option<u32>)> = BTreeMap::new();
        let mut by_aliases: BTreeMap<&str, Vec<u32>> = BTreeMap::new();
        let mut out = Self::default();
        for row in 0..names.len() {
            let name = names.get(row);
            let &mut (named, id) = by_name.entry(name).or_insert_with(|| {
                let id = (l.point || !name.is_empty()).then(|| vocab.get(&folded(name)).copied());
                (!Reference::get().generic_park(name), id.flatten())
            });
            out.named.push(named);
            let others: &[u32] = match &aliases {
                Some(a) => by_aliases.entry(a.get(row)).or_insert_with_key(|text| {
                    let found: BTreeSet<u32> = text
                        .split('|')
                        .filter(|a| !a.is_empty())
                        .filter_map(|a| vocab.get(&folded(a)).copied())
                        .collect();
                    found.into_iter().collect()
                }),
                None => &[],
            };
            for &k in id.iter().chain(others) {
                out.rows.push(row);
                out.ids.push(k);
            }
        }
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn folds_case_accents_and_spacing() {
        assert_eq!(folded("  Parc Régional "), "parc regional");
        assert_eq!(folded("Zuid  Kennemerland"), "zuid kennemerland");
        assert_eq!(folded("Straße"), "strasse");
    }

    #[test]
    fn keys_are_each_rows() {
        let names = Names {
            layers: vec![LayerNames {
                named: vec![true; 6],
                rows: vec![0, 2, 2, 5],
                ids: vec![7, 1, 3, 9],
            }],
        };
        assert_eq!(names.keys(0, 2), [1, 3]);
        assert_eq!(names.keys(0, 5), [9]);
        assert!(names.keys(0, 1).is_empty() && names.keys(0, 9).is_empty());
    }
}
