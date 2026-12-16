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
//! 3. **script folds** ([`KeyForm::Multi`] only): Han variants (Traditional and variant
//!    characters) to the Simplified form Unicode CLDR's Simplified-Traditional transform pairs
//!    them with ([`crate::hanfold`]), for matching only; the stored name is never changed.
//!    Japanese shinjitai/kyujitai pairs are not folded (no archived source gives them yet).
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
    /// case, punctuation folded. Every pack written before #14.
    #[default]
    Latin1,
    /// `"keys": "nfkc1"` (#14): NFKC, full case folding (`ß` -> `ss`, final `ς` -> `σ`), Han
    /// variant folding, then Latin1's punctuation steps. Marks are kept ("Hà Nội" stays "hà nội").
    /// An index written with it holds, for every name, both its own key and the key of its
    /// Latin1 key ([`KeyForm::index_keys`]), so a query keyed either way finds it.
    Multi,
}

impl KeyForm {
    /// The form a `names.json` declares (`"keys"`); None for one this reader doesn't know.
    pub fn from_meta(meta: &serde_json::Value) -> Option<Self> {
        match meta.get("keys") {
            None | Some(serde_json::Value::Null) => Some(Self::Latin1),
            Some(v) if v.as_str() == Some("latin1") => Some(Self::Latin1),
            Some(v) if v.as_str() == Some(MULTI) => Some(Self::Multi),
            _ => None,
        }
    }

    /// The form called `name` (`"latin1"`, `"nfkc1"`), None for another.
    pub fn from_name(name: &str) -> Option<Self> {
        match name {
            "latin1" => Some(Self::Latin1),
            MULTI => Some(Self::Multi),
            _ => None,
        }
    }

    /// The name a `names.json` records (`"keys"`).
    pub fn name(self) -> &'static str {
        match self {
            Self::Latin1 => "latin1",
            Self::Multi => MULTI,
        }
    }

    /// The keys an index written with this form stores for `text` (a code's when `code`, else a
    /// name's), distinct and non-empty: Latin1, its one key; Multi, the text's key and the key
    /// of its Latin1 key (queries arrive keyed by Latin1, and `Multi` of that must find it).
    pub fn index_keys(self, text: &str, code: bool) -> Vec<String> {
        let one = |form: Self, t: &str| if code { form.key(t) } else { form.city_key(t) };
        let mut out = vec![one(self, text)];
        if self == Self::Multi {
            let coarse = one(self, &one(Self::Latin1, text));
            if coarse != out[0] {
                out.push(coarse);
            }
        }
        out.retain(|k| !k.is_empty());
        out
    }

    /// The key of a code or any text: "N.Y." -> "ny", "Québec" -> "quebec", "Trinidad & Tobago"
    /// -> "trinidad and tobago".
    pub fn key(self, text: &str) -> String {
        match self {
            Self::Latin1 => latin1_key(text),
            Self::Multi => multi_key(text),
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

/// The `names.json` name of [`KeyForm::Multi`].
pub const MULTI: &str = "nfkc1";

/// Full case folding of one character, as Unicode's CaseFolding.txt (statuses C and F) has it
/// for the letters NFKC leaves: lower case, and the few whose folding differs.
fn fold_case(c: char, out: &mut String) {
    match c {
        'ß' | 'ẞ' => out.push_str("ss"),
        'ς' => out.push('σ'),
        'ϐ' => out.push('β'),
        'ϑ' => out.push('θ'),
        'ϕ' => out.push('φ'),
        'ϖ' => out.push('π'),
        'ϰ' => out.push('κ'),
        'ϱ' => out.push('ρ'),
        'ϵ' => out.push('ε'),
        'ẛ' => out.push('ṡ'),
        _ => out.extend(c.to_lowercase()),
    }
}

/// A Han character's folded form ([`crate::hanfold::FOLD`]), else the character.
fn fold_han(c: char) -> char {
    if (c as u32) < 0x2E80 {
        return c;
    }
    match crate::hanfold::FOLD.binary_search_by_key(&c, |&(t, _)| t) {
        Ok(i) => crate::hanfold::FOLD[i].1,
        Err(_) => c,
    }
}

fn multi_key(text: &str) -> String {
    let mut folded = String::with_capacity(text.len());
    for c in text.nfkc() {
        fold_case(c, &mut folded);
    }
    let folded: String = folded.nfc().map(fold_han).collect();
    let lower = folded.replace('’', "'").replace('.', " ").replace('&', " and ");
    let squashed = squash_separators(&lower);
    squash_separators(&join_single_letters(&squashed))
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
    use super::KeyForm;
    use super::KeyForm::{Latin1, Multi};

    #[test]
    fn multi_keys() {
        assert_eq!(Multi.key("Ｑｕéｂｅｃ"), "québec");
        assert_eq!(Multi.key("Straße"), "strasse");
        assert_eq!(Multi.key("STRASSE"), Multi.key("straße"));
        assert_eq!(Multi.key("ΣΟΦΟΣ"), Multi.key("σοφος"));
        assert_eq!(Multi.key("臺灣"), Multi.key("台湾"));
        assert_eq!(Multi.key("臺北市"), "台北市");
        assert_eq!(Multi.key("ｶﾀｶﾅ"), "カタカナ");
        assert_eq!(Multi.key("Hà Nội"), "hà nội");
        assert_ne!(Multi.key("Hà Nội"), Multi.key("Ha Noi"));
        assert_eq!(Multi.key("القاهرة"), "القاهرة");
        assert_eq!(Multi.key("МОСКВА"), "москва");
        assert_eq!(Multi.key("Йошкар-Ола"), "йошкар ола");
        assert_eq!(Multi.key("चेन्नई"), "चेन्नई");
        assert_eq!(Multi.key("N.Y."), "ny");
        assert_eq!(Multi.city_key("St. Paul"), "saint paul");
        assert_eq!(Multi.key(""), "");
    }

    #[test]
    fn multi_is_idempotent() {
        for t in [
            "Hà Nội",
            "臺灣",
            "Straße",
            "St. Paul",
            "Ｑｕｅｂｅｃ",
            "Йошкар-Ола",
            "N Y C",
            "ΣΟΦΟΣ",
        ] {
            let k = Multi.city_key(t);
            assert_eq!(Multi.city_key(&k), k, "{t}");
        }
    }

    #[test]
    fn multi_index_keys_find_latin1_queries() {
        // a query arrives keyed by Latin1; Multi of that must be one of the name's index keys
        for name in [
            "Hà Nội",
            "Québec",
            "臺北",
            "Straße",
            "Йошкар-Ола",
            "चेन्नई",
            "Zürich",
        ] {
            let keys = Multi.index_keys(name, false);
            assert!(keys.contains(&Multi.city_key(name)), "{name}");
            assert!(keys.contains(&Multi.city_key(&Latin1.city_key(name))), "{name}");
        }
        assert_eq!(Latin1.index_keys("Québec", false), ["quebec"]);
        assert_eq!(Multi.index_keys("Paris", false), ["paris"]);
        assert_eq!(Multi.index_keys("CA-ON", true), ["ca on"]);
        assert!(Multi.index_keys("...", false).is_empty());
    }

    #[test]
    fn forms_by_name() {
        assert_eq!(KeyForm::from_name("nfkc1"), Some(Multi));
        assert_eq!(
            KeyForm::from_meta(&serde_json::json!({"keys": "nfkc1"})),
            Some(Multi)
        );
        assert_eq!(KeyForm::from_meta(&serde_json::json!({})), Some(Latin1));
        assert_eq!(KeyForm::from_meta(&serde_json::json!({"keys": "x"})), None);
        assert_eq!(Multi.name(), "nfkc1");
    }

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
