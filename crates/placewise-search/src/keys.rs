//! How text becomes a key that names are compared by (docs/search.md, "Keys").
//!
//! A pack's name index holds keys made by one [`KeyForm`]; a query is keyed by the form of each
//! index it is matched against, never by one global rule. So a later form can change what a key
//! is (#14: NFKC rather than NFKD with the marks dropped, full case folding, Han variant folding
//! for matching only) for packs written with it, while packs written before keep theirs: the form
//! is read from `names.json` (`"keys"`, absent in every pack so far: [`KeyForm::Latin1`]).
//!
//! A form is a pipeline of steps over the text:
//!
//! 1. **compatibility**: [`KeyForm::Latin1`] decomposes (NFKD) and drops combining marks, which
//!    folds accents and width ("Québec", "Ｑｕｅｂｅｃ" -> "quebec"). This is what loses meaning
//!    in scripts whose marks are letters (Devanagari vowel signs survive it; Vietnamese tones do
//!    not); a multilingual form composes (NFKC) and keeps them.
//! 2. **case**: lower case (Python's `str.lower`, as the writer used); a later form folds case
//!    fully (`ß` -> `ss`).
//! 3. **script folds** (none yet): Han variants (traditional and simplified, Japanese shinjitai)
//!    to one form for matching only; the stored name is never changed.
//! 4. **punctuation**: `’` as `'`, dots dropped, `&` as "and", hyphens, dashes, underscores and
//!    space runs as one space, single letters run together ("N Y" -> "ny").
//! 5. **expansions**, names only ([`KeyForm::city_key`]): St / Ft / Mt as Saint / Fort / Mount.

use unicode_normalization::UnicodeNormalization;
use unicode_normalization::char::canonical_combining_class;

use crate::text::{is_space, is_word};

/// A way of making keys; a name index records which it was written with.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Default)]
pub enum KeyForm {
    /// `placewise.constants._keys.key` and `city_key`: NFKD with combining marks dropped, lower
    /// case, punctuation folded. Every pack so far.
    #[default]
    Latin1,
}

impl KeyForm {
    /// The form a `names.json` declares (`"keys"`); None for one this reader doesn't know.
    pub fn from_meta(meta: &serde_json::Value) -> Option<Self> {
        match meta.get("keys") {
            None | Some(serde_json::Value::Null) => Some(Self::Latin1),
            Some(v) if v.as_str() == Some("latin1") => Some(Self::Latin1),
            _ => None,
        }
    }

    /// The key of a code or any text: "N.Y." -> "ny", "Québec" -> "quebec", "Trinidad & Tobago"
    /// -> "trinidad and tobago".
    pub fn key(self, text: &str) -> String {
        match self {
            Self::Latin1 => latin1_key(text),
        }
    }

    /// The key of a name: [`key`](Self::key) with St / Ft / Mt spelled out, so "St Paul",
    /// "St. Paul" and "Saint Paul" compare equal.
    pub fn city_key(self, text: &str) -> String {
        let mut k = self.key(text);
        for (short, full) in [("st", "saint"), ("ft", "fort"), ("mt", "mount")] {
            k = replace_word(&k, short, full);
        }
        k
    }
}

fn separator(c: char) -> bool {
    is_space(c) || matches!(c, '-' | '‐' | '‑' | '‒' | '–' | '—' | '―' | '−' | '_')
}

/// Runs of separators as one space, then trimmed.
fn squash_separators(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut gap = false;
    for c in text.chars() {
        if separator(c) {
            gap = true;
        } else {
            if gap && !out.is_empty() {
                out.push(' ');
            }
            gap = false;
            out.push(c);
        }
    }
    out
}

fn latin1_key(text: &str) -> String {
    let decomposed: String = if text.is_ascii() {
        text.to_string()
    } else {
        text.nfkd()
            .filter(|&c| canonical_combining_class(c) == 0)
            .collect()
    };
    let lower = decomposed
        .to_lowercase()
        .replace('’', "'")
        .replace('.', " ")
        .replace('&', " and ");
    let squashed = squash_separators(&lower);
    squash_separators(&join_single_letters(&squashed))
}

/// Drop each space between two single word characters ("n y c" -> "nyc"): the space of
/// `(?<=\b\w) (?=\w\b)`, every lookaround read on the original text.
fn join_single_letters(text: &str) -> String {
    let c: Vec<char> = text.chars().collect();
    let word = |i: isize| i >= 0 && (i as usize) < c.len() && is_word(c[i as usize]);
    let mut out = String::with_capacity(text.len());
    for (i, &ch) in c.iter().enumerate() {
        let i = i as isize;
        if ch == ' ' && word(i - 1) && !word(i - 2) && word(i + 1) && !word(i + 2) {
            continue;
        }
        out.push(ch);
    }
    out
}

/// `re.sub(r"\b<short>\b", full, text)`.
fn replace_word(text: &str, short: &str, full: &str) -> String {
    if !text.contains(short) {
        return text.to_string();
    }
    let c: Vec<char> = text.chars().collect();
    let s: Vec<char> = short.chars().collect();
    let mut out = String::with_capacity(text.len() + 8);
    let mut i = 0;
    while i < c.len() {
        let fits = c[i..].starts_with(&s)
            && (i == 0 || !is_word(c[i - 1]))
            && c.get(i + s.len()).is_none_or(|&n| !is_word(n));
        if fits {
            out.push_str(full);
            i += s.len();
        } else {
            out.push(c[i]);
            i += 1;
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::KeyForm::Latin1;

    #[test]
    fn keys() {
        assert_eq!(Latin1.key("N.Y."), "ny");
        assert_eq!(Latin1.key("Québec"), "quebec");
        assert_eq!(Latin1.key("Trinidad & Tobago"), "trinidad and tobago");
        assert_eq!(
            Latin1.key("  Saint–Jean-sur_Richelieu "),
            "saint jean sur richelieu"
        );
        assert_eq!(Latin1.key("O’Hare"), "o'hare");
        assert_eq!(Latin1.key("N Y C"), "nyc");
        assert_eq!(Latin1.key("Ｑｕｅｂｅｃ"), "quebec");
        assert_eq!(Latin1.city_key("St. Paul"), "saint paul");
        assert_eq!(Latin1.city_key("Mt Fuji, Ft Worth"), "mount fuji, fort worth");
        assert_eq!(Latin1.city_key("Stanley st"), "stanley saint");
        assert_eq!(Latin1.city_key(""), "");
    }
}
