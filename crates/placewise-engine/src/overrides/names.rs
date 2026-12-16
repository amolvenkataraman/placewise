//! Forward search by override (`placewise.overrides.rules.names`): the place ids a name means
//! under alias, rename, region and add rules, and what search leaves out or renames.

use std::collections::BTreeSet;

use placewise_pack::sphere::haversine_km;

use super::Overrides;
use super::rules::Rule;
use crate::casefold::casefold;
use crate::text::words;

/// An alias with `near` applies to searches centred this close to its point (km).
pub const ALIAS_NEAR_KM: f64 = 50.0;

/// How names compare: case folded, runs of space as one.
pub fn norm(text: &str) -> String {
    words(&casefold(text)).collect::<Vec<_>>().join(" ")
}

impl Overrides {
    /// Ids hidden by a hide rule or removed by a region rule.
    pub fn hidden_ids(&self) -> BTreeSet<String> {
        self.entries
            .iter()
            .filter_map(|e| match &e.rule {
                Rule::Hide { id } | Rule::Region { id, remove: true, .. } => Some(id.clone()),
                _ => None,
            })
            .collect()
    }

    /// Place ids `text` means by override, highest precedence first: alias rules, then the
    /// names and aliases rename, region and add rules give. `country` (alpha-2) and `near`
    /// (lat, lon) skip aliases restricted to somewhere else; hidden ids are left out.
    pub fn resolve_name(&self, text: &str, country: Option<&str>, near: Option<(f64, f64)>) -> Vec<String> {
        let key = norm(text);
        let hidden = self.hidden_ids();
        let mut found: Vec<String> = Vec::new();
        for entry in self.entries.iter().rev() {
            let (names, target): (Vec<&str>, &str) = match &entry.rule {
                Rule::Alias {
                    text,
                    means,
                    country: c,
                    near: n,
                } => {
                    if !alias_applies(c.as_deref(), *n, country, near) {
                        continue;
                    }
                    (vec![text.as_str()], means)
                }
                Rule::Rename { id, name, aliases } => (
                    std::iter::once(name).chain(aliases).map(String::as_str).collect(),
                    id,
                ),
                Rule::Region {
                    id,
                    label,
                    aliases,
                    remove: false,
                    ..
                } => (
                    label
                        .iter()
                        .filter(|l| !l.is_empty())
                        .chain(aliases)
                        .map(String::as_str)
                        .collect(),
                    id,
                ),
                Rule::Add {
                    id: Some(id), name, ..
                } => (vec![name.as_str()], id),
                _ => continue,
            };
            if !hidden.contains(target)
                && !found.iter().any(|f| f == target)
                && names.iter().any(|n| norm(n) == key)
            {
                found.push(target.to_string());
            }
        }
        found
    }
}

fn alias_applies(
    rule_country: Option<&str>,
    rule_near: Option<(f64, f64)>,
    country: Option<&str>,
    near: Option<(f64, f64)>,
) -> bool {
    if let (Some(rc), Some(c)) = (rule_country, country)
        && !rc.is_empty()
        && !c.is_empty()
        && rc.to_uppercase() != c.to_uppercase()
    {
        return false;
    }
    if let (Some((a, b)), Some((lat, lon))) = (rule_near, near) {
        return haversine_km(a, b, lat, lon) <= ALIAS_NEAR_KM;
    }
    true
}

impl Overrides {
    /// The name and aliases the last rename rule for `id` gives it (search shows them).
    pub fn renamed(&self, id: &str) -> Option<(&str, &[String])> {
        self.entries.iter().rev().find_map(|e| match &e.rule {
            Rule::Rename { id: r, name, aliases } if r == id => Some((name.as_str(), aliases.as_slice())),
            _ => None,
        })
    }

    /// The last add rule giving a place this id: (kind, name, point, radius in m).
    pub fn added(&self, id: &str) -> Option<(&str, &str, (f64, f64), f64)> {
        self.entries.iter().rev().find_map(|e| match &e.rule {
            Rule::Add {
                id: Some(r),
                kind,
                name,
                point,
                radius_m,
                ..
            } if r == id => Some((kind.as_str(), name.as_str(), *point, *radius_m)),
            _ => None,
        })
    }
}
