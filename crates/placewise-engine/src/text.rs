//! Character classes as the Python package has them (`str.isspace`, `str.isdigit`, `str.isupper`,
//! `re`'s `\w` and `\d`), so text reads the same on both sides, and the key the reference tables
//! compare names by (`placewise.constants._keys`: [`key`], [`city_key`]), which search's
//! `KeyForm::Latin1` is.
//! Tables follow the `unicode-general-category` crate's Unicode version; Python's may be older,
//! which only matters for characters assigned since.

use unicode_general_category::{GeneralCategory as G, get_general_category};
use unicode_normalization::UnicodeNormalization;
use unicode_normalization::char::canonical_combining_class;

/// `str.isspace()`: Unicode White_Space plus the information separators U+001C..U+001F.
pub fn is_space(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}

/// `re`'s `\w` on str patterns: letters, numbers (every N category) and `_`.
pub fn is_word(c: char) -> bool {
    c == '_'
        || matches!(
            get_general_category(c),
            G::UppercaseLetter
                | G::LowercaseLetter
                | G::TitlecaseLetter
                | G::ModifierLetter
                | G::OtherLetter
                | G::DecimalNumber
                | G::LetterNumber
                | G::OtherNumber
        )
}

/// `re`'s `\d` on str patterns: decimal digits (Nd) of any script.
pub fn is_decimal(c: char) -> bool {
    get_general_category(c) == G::DecimalNumber
}

/// Characters other than Nd whose Numeric_Type is Digit (superscripts, circled digits ...).
const DIGIT_TYPE: [(u32, u32); 20] = [
    (0xb2, 0xb3),
    (0xb9, 0xb9),
    (0x1369, 0x1371),
    (0x19da, 0x19da),
    (0x2070, 0x2070),
    (0x2074, 0x2079),
    (0x2080, 0x2089),
    (0x2460, 0x2468),
    (0x2474, 0x247c),
    (0x2488, 0x2490),
    (0x24ea, 0x24ea),
    (0x24f5, 0x24fd),
    (0x24ff, 0x24ff),
    (0x2776, 0x277e),
    (0x2780, 0x2788),
    (0x278a, 0x2792),
    (0x10a40, 0x10a43),
    (0x10e60, 0x10e68),
    (0x11052, 0x1105a),
    (0x1f100, 0x1f10a),
];

/// `str.isdigit()` for one character: Nd, or Numeric_Type Digit.
pub fn is_digit(c: char) -> bool {
    is_decimal(c) || DIGIT_TYPE.iter().any(|&(a, b)| (a..=b).contains(&(c as u32)))
}

/// `str.isupper()`: at least one cased character, and none lower or title case.
pub fn is_upper(s: &str) -> bool {
    let mut cased = false;
    for c in s.chars() {
        if c.is_lowercase() || get_general_category(c) == G::TitlecaseLetter {
            return false;
        }
        cased |= c.is_uppercase();
    }
    cased
}

/// `str.split()` with no argument: the runs of non-space characters.
pub fn words(s: &str) -> impl Iterator<Item = &str> {
    s.split(is_space).filter(|w| !w.is_empty())
}

/// `" ".join(s.split())`.
pub fn squash(s: &str) -> String {
    words(s).collect::<Vec<_>>().join(" ")
}

/// `str.strip()`.
pub fn strip(s: &str) -> &str {
    s.trim_matches(is_space)
}

/// Length in code points, as Python's `len(str)`.
pub fn chars(s: &str) -> usize {
    s.chars().count()
}

/// `str.casefold()` for the letters names use: lower case, with `ß` as "ss" and final `ς` as `σ`.
pub fn casefold(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        match c {
            'ß' | 'ẞ' => out.push_str("ss"),
            'ς' => out.push('σ'),
            _ => out.extend(c.to_lowercase()),
        }
    }
    out
}

/// `placewise.engine.naming.rules.fold`: a name for comparison, case and accents ignored, trimmed.
pub fn fold(name: &str) -> String {
    if name.is_ascii() {
        return strip(&name.to_ascii_lowercase()).to_string();
    }
    let bare: String = name
        .nfkd()
        .filter(|&c| canonical_combining_class(c) == 0)
        .collect();
    strip(&casefold(&bare)).to_string()
}

/// `placewise.constants._keys.key`: NFKD with combining marks dropped, lower case, `’` as `'`,
/// dots dropped, `&` as "and", hyphens, dashes, underscores and space runs as one space, single
/// letters run together: "N.Y." -> "ny", "Québec" -> "quebec".
pub fn key(text: &str) -> String {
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

/// `placewise.constants._keys.city_key`: [`key`] with St / Ft / Mt spelled out.
pub fn city_key(text: &str) -> String {
    expand_abbreviations(key(text))
}

/// St / Ft / Mt as Saint / Fort / Mount, whole words only.
pub fn expand_abbreviations(mut k: String) -> String {
    for (short, full) in [("st", "saint"), ("ft", "fort"), ("mt", "mount")] {
        k = replace_word(&k, short, full);
    }
    k
}

/// A separator of words in a key: space, a hyphen or dash, or `_`.
pub fn separator(c: char) -> bool {
    is_space(c) || matches!(c, '-' | '‐' | '‑' | '‒' | '–' | '—' | '―' | '−' | '_')
}

/// Runs of separators as one space, then trimmed.
pub fn squash_separators(text: &str) -> String {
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

/// Drop each space between two single word characters ("n y c" -> "nyc"): the space of
/// `(?<=\b\w) (?=\w\b)`, every lookaround read on the original text.
pub fn join_single_letters(text: &str) -> String {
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
pub fn replace_word(text: &str, short: &str, full: &str) -> String {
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
    use super::*;

    #[test]
    fn classes() {
        assert!(is_space('\u{1f}') && is_space('\u{3000}') && !is_space('x'));
        assert!(is_word('é') && is_word('_') && is_word('²') && !is_word('-') && !is_word('\u{301}'));
        assert!(is_digit('²') && is_digit('٣') && !is_decimal('²'));
        assert!(is_upper("YYZ") && is_upper("M5V") && !is_upper("Yyz") && !is_upper("123"));
        assert_eq!(squash("  a \t b\u{3000}c "), "a b c");
    }
}
