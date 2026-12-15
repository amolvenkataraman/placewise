//! Character classes as the Python package has them (`str.isspace`, `str.isdigit`, `str.isupper`,
//! `re`'s `\w` and `\d`), so text reads the same on both sides while search moves to Rust.
//! Tables follow the `unicode-general-category` crate's Unicode version; Python's may be older,
//! which only matters for characters assigned since.

use unicode_general_category::{GeneralCategory as G, get_general_category};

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
