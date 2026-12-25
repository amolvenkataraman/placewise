//! Pure naming rules on plain values (placewise.engine.naming.rules, docs/naming.md).

use unicode_normalization::UnicodeNormalization;
use unicode_normalization::char::canonical_combining_class;

use super::Tables;

/// A subdivision's kind by its StatCan type code.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CsdKind {
    Municipal,
    Rural,
    Unorganized,
}

/// The cities a census metropolitan area's name lists ("Kitchener - Cambridge - Waterloo").
pub fn cma_cities(name: &str) -> Vec<&str> {
    name.split(" - ")
        .map(str::trim)
        .filter(|p| !p.is_empty())
        .collect()
}

/// Whether a locality's city is its metro's head city rather than itself: fewer than
/// city_keep_population people, and the head has city_roll_up_ratio times as many. Unknown
/// populations never roll up.
pub fn rolls_up(t: &Tables, population: Option<f64>, head: Option<f64>) -> bool {
    match (population, head) {
        (Some(p), Some(h)) if p >= 0.0 && h >= 0.0 => {
            p < t.city_keep_population && h >= t.city_roll_up_ratio * p
        }
        _ => false,
    }
}

pub fn csd_kind(t: &Tables, csdtype: &str) -> CsdKind {
    if t.csd_unorganized.iter().any(|c| c == csdtype) {
        CsdKind::Unorganized
    } else if t.csd_rural.iter().any(|c| c == csdtype) {
        CsdKind::Rural
    } else {
        CsdKind::Municipal
    }
}

/// A post office's name without its type ("Whitefield S.O" -> "Whitefield"): bracketed words
/// dropped, then the words before the first type (`office_suffixes`, one word or a few, dots
/// ignored) after the first word. Nothing left: the name. Python's rules.office_area_name.
pub fn office_area_name(t: &Tables, name: &str) -> String {
    let unbracketed = drop_brackets(name);
    let words: Vec<&str> = unbracketed.split_whitespace().collect();
    let key = |w: &str| py_upper(w).replace('.', "");
    let keys: Vec<String> = words.iter().map(|w| key(w)).collect();
    let types: Vec<Vec<String>> = t
        .office_suffixes
        .iter()
        .map(|s| s.split_whitespace().map(key).collect())
        .collect();
    let cut = (1..words.len())
        .find(|&i| {
            types
                .iter()
                .any(|ty| !ty.is_empty() && keys.len() >= i + ty.len() && keys[i..i + ty.len()] == ty[..])
        })
        .unwrap_or(words.len());
    let area = words[..cut].join(" ");
    let area = area.trim();
    if area.is_empty() {
        name.trim().to_string()
    } else {
        area.to_string()
    }
}

/// `text` with each innermost bracketed group ("(Khorda)") replaced by a space, left to right in
/// one pass: Python's `re.sub(r"\([^()]*\)", " ", text)`.
fn drop_brackets(text: &str) -> String {
    let chars: Vec<char> = text.chars().collect();
    let mut out = String::with_capacity(text.len());
    let mut i = 0;
    while i < chars.len() {
        if chars[i] == '(' {
            if let Some(j) = chars[i + 1..].iter().position(|&c| c == '(' || c == ')') {
                if chars[i + 1 + j] == ')' {
                    out.push(' ');
                    i += j + 2;
                    continue;
                }
            }
        }
        out.push(chars[i]);
        i += 1;
    }
    out
}

fn py_upper(s: &str) -> String {
    s.to_uppercase()
}

/// A name for comparison: case and accents ignored (NFKD, combining marks dropped, case folded).
pub fn fold(name: &str) -> String {
    let lower = if name.is_ascii() {
        name.to_ascii_lowercase()
    } else {
        let bare: String = name
            .nfkd()
            .filter(|&c| canonical_combining_class(c) == 0)
            .collect();
        casefold(&bare)
    };
    lower.trim().to_string()
}

/// Python's str.casefold for what NFKD leaves: lower case, with the full foldings that differ
/// from it (ß and ẞ as "ss", final sigma as sigma, long s as s).
fn casefold(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        match c {
            'ß' | 'ẞ' => out.push_str("ss"),
            'ς' => out.push('σ'),
            'ſ' => out.push('s'),
            _ => out.extend(c.to_lowercase()),
        }
    }
    out
}

/// Whether `name` is `base` with words added ("East Los Angeles" extends "Los Angeles").
pub fn extends(name: &str, base: &str) -> bool {
    extends_folded(&fold(name), &fold(base))
}

/// [`extends`], of names already folded.
pub fn extends_folded(name: &str, base: &str) -> bool {
    let words: Vec<&str> = name.split_whitespace().collect();
    let inner: Vec<&str> = base.split_whitespace().collect();
    let n = inner.len();
    0 < n && n < words.len() && words.windows(n).any(|w| w == inner.as_slice())
}

pub fn same_name(a: &str, b: &str) -> bool {
    !a.is_empty() && !b.is_empty() && fold(a) == fold(b)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn folds_and_extends() {
        assert_eq!(fold(" Québec "), "quebec");
        assert_eq!(fold("Straße"), "strasse");
        assert!(same_name("MONTRÉAL", "montreal"));
        assert!(extends("East Los Angeles", "Los Angeles"));
        assert!(!extends("Los Angeles", "Los Angeles"));
        assert!(!extends("Losa", "Los"));
        assert_eq!(
            cma_cities("Kitchener - Cambridge - Waterloo"),
            ["Kitchener", "Cambridge", "Waterloo"]
        );
        let t = Tables::default();
        assert_eq!(office_area_name(&t, "Whitefield S.O"), "Whitefield");
        assert_eq!(office_area_name(&t, "Gandhi Bazar SO Amritsar"), "Gandhi Bazar");
        assert_eq!(office_area_name(&t, "SO"), "SO");
        assert_eq!(office_area_name(&t, "Chinchvan B. O."), "Chinchvan");
        assert_eq!(office_area_name(&t, "Swaraj Dweep SO."), "Swaraj Dweep");
        assert_eq!(office_area_name(&t, "Mahua (Ambah So)B.O"), "Mahua");
        assert_eq!(office_area_name(&t, "Vidyanagar S.O(Ballari)"), "Vidyanagar");
        assert_eq!(office_area_name(&t, "Lunglei M.D.G"), "Lunglei");
        assert_eq!(office_area_name(&t, "Dhoraji DG ND TSO"), "Dhoraji DG");
        assert_eq!(office_area_name(&t, "Goalpara Head Post Office"), "Goalpara");
        assert_eq!(office_area_name(&t, "Old Town S.O (Khorda)"), "Old Town");
        assert!(rolls_up(&t, Some(1_000.0), Some(10_000.0)));
        assert!(!rolls_up(&t, Some(1_000.0), None));
    }
}
