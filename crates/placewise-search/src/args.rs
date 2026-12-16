//! The caller's context arguments, checked and normalised (the port of
//! `placewise.search.context`'s `countries_of`, `admin1_of` and `kinds_of`), with the Python
//! package's error messages, so every binding refuses the same arguments the same way.

use std::collections::BTreeSet;

use placewise_engine::reference::Reference;
use placewise_engine::text::{key, strip};

use crate::coords::py_repr;
use crate::reading::{is_alpha, readings};

/// One argument value: its text (`str(x)`) and how the caller's language shows it (Python's
/// `repr`), for messages.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Arg {
    pub text: String,
    pub shown: String,
}

impl Arg {
    /// A text argument, shown as Python shows a str.
    pub fn text(text: &str) -> Self {
        Self {
            text: text.to_string(),
            shown: py_repr(text),
        }
    }
}

/// Alpha-2 codes for a country argument: codes (alpha-2, alpha-3, numeric), names or aliases.
pub fn countries_of(items: &[Arg]) -> Result<BTreeSet<String>, String> {
    let t = Reference::get();
    let mut out = BTreeSet::new();
    for item in items {
        match t.country(&item.text) {
            Some(c) => {
                out.insert(c.alpha2.clone());
            }
            None => {
                let names = t
                    .countries
                    .iter()
                    .flat_map(|c| std::iter::once(&c.name).chain(&c.aliases));
                let why = not_found("country", &item.text, &item.shown, names);
                return Err(format!("country={}: {why}", item.shown));
            }
        }
    }
    Ok(out)
}

/// (country or None, code) pairs for an admin1 argument: "TX", "Texas", "US-TX", "Ontario";
/// readings in `countries` first when there are any there.
pub fn admin1_of(
    items: &[Arg],
    countries: &BTreeSet<String>,
) -> Result<Vec<(Option<String>, String)>, String> {
    let mut out: Vec<(Option<String>, String)> = Vec::new();
    for item in items {
        let text = strip(&item.text);
        if let Some((cc, code)) = text.split_once('-')
            && cc.chars().count() == 2
            && is_alpha(cc)
            && !code.is_empty()
            && !text.contains(' ')
        {
            out.push((Some(cc.to_uppercase()), code.to_uppercase()));
            continue;
        }
        let found: Vec<(String, String)> = readings(text)
            .into_iter()
            .filter_map(|r| r.admin1.map(|a| (r.country, a)))
            .collect();
        let inside: Vec<_> = found
            .iter()
            .filter(|(c, _)| countries.contains(c))
            .cloned()
            .collect();
        let found = if countries.is_empty() || inside.is_empty() {
            found
        } else {
            inside
        };
        if found.is_empty() {
            return Err(format!(
                "admin1={}: not a state, province or region placewise knows",
                item.shown
            ));
        }
        out.extend(found.into_iter().map(|(c, a)| (Some(c), a)));
    }
    let mut unique = Vec::with_capacity(out.len());
    for pair in out {
        if !unique.contains(&pair) {
            unique.push(pair);
        }
    }
    Ok(unique)
}

/// PLACE_KINDS indexes for a kinds argument ("city", "park", "water", "ski area" ...).
pub fn kinds_of(items: &[Arg]) -> Result<BTreeSet<u8>, String> {
    let t = Reference::get();
    let mut out = BTreeSet::new();
    for item in items {
        match t.kind_index(&item.text).and_then(|i| u8::try_from(i).ok()) {
            Some(i) => {
                out.insert(i);
            }
            None => {
                return Err(format!(
                    "kinds: unknown kind {}; known: {}",
                    item.shown,
                    t.place_kinds.join(", ")
                ));
            }
        }
    }
    Ok(out)
}

/// `placewise.world._resolve.not_found`'s message: "no <what> <shown>", with up to three close
/// names (`difflib.get_close_matches` over the names' keys, cutoff 0.6).
pub fn not_found<'a>(what: &str, text: &str, shown: &str, names: impl Iterator<Item = &'a String>) -> String {
    let mut by_key: Vec<(String, &str)> = Vec::new();
    for name in names {
        let k = key(name);
        if !by_key.iter().any(|(have, _)| *have == k) {
            by_key.push((k, name));
        }
    }
    let word: Vec<char> = key(text).chars().collect();
    let mut scored: Vec<(f64, &str, &str)> = Vec::new();
    for (k, name) in &by_key {
        let a: Vec<char> = k.chars().collect();
        let r = ratio(&a, &word);
        if r >= 0.6 {
            scored.push((r, k, name));
        }
    }
    // heapq.nlargest over (ratio, key): the highest ratio first, ties by the greater key
    scored.sort_by(|x, y| y.0.total_cmp(&x.0).then_with(|| y.1.cmp(x.1)));
    let close: Vec<String> = scored.iter().take(3).map(|(_, _, n)| py_repr(n)).collect();
    let hint = if close.is_empty() {
        String::new()
    } else {
        format!("; did you mean {}?", close.join(", "))
    };
    format!("no {what} {shown}{hint}")
}

/// `difflib.SequenceMatcher(None, a, b).ratio()` for a `b` under 200 elements (no junk, no
/// popular elements): 2 * matched / (len a + len b).
fn ratio(a: &[char], b: &[char]) -> f64 {
    let total = a.len() + b.len();
    if total == 0 {
        return 1.0;
    }
    let mut matched = 0;
    let mut queue = vec![(0, a.len(), 0, b.len())];
    while let Some((alo, ahi, blo, bhi)) = queue.pop() {
        let (i, j, k) = longest_match(a, b, alo, ahi, blo, bhi);
        if k > 0 {
            matched += k;
            if alo < i && blo < j {
                queue.push((alo, i, blo, j));
            }
            if i + k < ahi && j + k < bhi {
                queue.push((i + k, ahi, j + k, bhi));
            }
        }
    }
    2.0 * matched as f64 / total as f64
}

/// `find_longest_match`: the earliest longest common run of a[alo..ahi] and b[blo..bhi].
fn longest_match(
    a: &[char],
    b: &[char],
    alo: usize,
    ahi: usize,
    blo: usize,
    bhi: usize,
) -> (usize, usize, usize) {
    let (mut besti, mut bestj, mut best) = (alo, blo, 0);
    let mut prev = vec![0usize; b.len() + 1];
    for (i, ai) in a.iter().enumerate().take(ahi).skip(alo) {
        let mut next = vec![0usize; b.len() + 1];
        for j in blo..bhi {
            if *ai == b[j] {
                let k = if j > 0 { prev[j - 1] } else { 0 } + 1;
                next[j] = k;
                if k > best {
                    (besti, bestj, best) = (i + 1 - k, j + 1 - k, k);
                }
            }
        }
        prev = next;
    }
    (besti, bestj, best)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn args(items: &[&str]) -> Vec<Arg> {
        items.iter().map(|s| Arg::text(s)).collect()
    }

    #[test]
    fn countries() {
        let got = countries_of(&args(&["CA", "usa", "124", "Germany"])).unwrap();
        assert_eq!(got.into_iter().collect::<Vec<_>>(), ["CA", "DE", "US"]);
        let err = countries_of(&args(&["Canadaa"])).unwrap_err();
        assert_eq!(
            err,
            "country='Canadaa': no country 'Canadaa'; did you mean 'Canada', 'Uganda', 'Rwanda'?"
        );
    }

    #[test]
    fn admin1() {
        let none = BTreeSet::new();
        let tx = admin1_of(&args(&["TX", "US-tx", "Texas"]), &none).unwrap();
        assert_eq!(tx, [(Some("US".into()), "TX".into())]);
        let ca: BTreeSet<String> = ["CA".to_string()].into();
        assert_eq!(
            admin1_of(&args(&["ON"]), &ca).unwrap(),
            [(Some("CA".into()), "ON".into())]
        );
        assert_eq!(
            admin1_of(&args(&["Narnia"]), &none).unwrap_err(),
            "admin1='Narnia': not a state, province or region placewise knows"
        );
    }

    #[test]
    fn kinds() {
        let t = Reference::get();
        let city = t.place_kinds.iter().position(|k| k == "locality").unwrap() as u8;
        assert_eq!(kinds_of(&args(&["city", "Locality"])).unwrap(), [city].into());
        assert!(
            kinds_of(&args(&["spaceport"]))
                .unwrap_err()
                .starts_with("kinds: unknown kind 'spaceport'; known: country, admin1")
        );
    }

    #[test]
    fn ratios_follow_difflib() {
        let c = |s: &str| s.chars().collect::<Vec<_>>();
        assert_eq!(ratio(&c("abcd"), &c("bcde")), 0.75);
        assert_eq!(ratio(&c(""), &c("")), 1.0);
        assert_eq!(ratio(&c("canada"), &c("canadaa")), 12.0 / 13.0);
    }
}
