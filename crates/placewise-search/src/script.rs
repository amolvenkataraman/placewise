//! The script a text is written in, as the name index records it for each entry and search reads
//! it for a query (docs/pack-format.md, "Each entry's languages and script").
//!
//! Coarse, by Unicode block: one ISO 15924 code for a text whose letters are all in one script,
//! `""` for a text with no letters or letters of several. Han characters are `Hani` whatever their
//! variant (Simplified or Traditional is a name's tag, not its letters'); kana, with or without
//! Han, are `Jpan`; Hangul with Han is `Kore`. Digits, spaces and punctuation are no letters, so
//! "台北101" is `Hani`, and "Paris 巴黎" is `""`.

/// Each block's script, ascending and disjoint; a letter outside every block counts for none.
const BLOCKS: [(u32, u32, &str); 70] = [
    (0x0000, 0x02AF, "Latn"),
    (0x0370, 0x03FF, "Grek"),
    (0x0400, 0x052F, "Cyrl"),
    (0x0530, 0x058F, "Armn"),
    (0x0590, 0x05FF, "Hebr"),
    (0x0600, 0x06FF, "Arab"),
    (0x0700, 0x074F, "Syrc"),
    (0x0750, 0x077F, "Arab"),
    (0x0780, 0x07BF, "Thaa"),
    (0x07C0, 0x07FF, "Nkoo"),
    (0x08A0, 0x08FF, "Arab"),
    (0x0900, 0x097F, "Deva"),
    (0x0980, 0x09FF, "Beng"),
    (0x0A00, 0x0A7F, "Guru"),
    (0x0A80, 0x0AFF, "Gujr"),
    (0x0B00, 0x0B7F, "Orya"),
    (0x0B80, 0x0BFF, "Taml"),
    (0x0C00, 0x0C7F, "Telu"),
    (0x0C80, 0x0CFF, "Knda"),
    (0x0D00, 0x0D7F, "Mlym"),
    (0x0D80, 0x0DFF, "Sinh"),
    (0x0E00, 0x0E7F, "Thai"),
    (0x0E80, 0x0EFF, "Laoo"),
    (0x0F00, 0x0FFF, "Tibt"),
    (0x1000, 0x109F, "Mymr"),
    (0x10A0, 0x10FF, "Geor"),
    (0x1100, 0x11FF, "Hang"),
    (0x1200, 0x139F, "Ethi"),
    (0x13A0, 0x13FF, "Cher"),
    (0x1400, 0x167F, "Cans"),
    (0x1780, 0x17FF, "Khmr"),
    (0x1800, 0x18AF, "Mong"),
    (0x18B0, 0x18FF, "Cans"),
    (0x1B00, 0x1B7F, "Bali"),
    (0x1B80, 0x1BBF, "Sund"),
    (0x1C50, 0x1C7F, "Olck"),
    (0x1C80, 0x1C8F, "Cyrl"),
    (0x1C90, 0x1CBF, "Geor"),
    (0x1D00, 0x1DBF, "Latn"),
    (0x1E00, 0x1EFF, "Latn"),
    (0x1F00, 0x1FFF, "Grek"),
    (0x2C60, 0x2C7F, "Latn"),
    (0x2D00, 0x2D2F, "Geor"),
    (0x2D30, 0x2D7F, "Tfng"),
    (0x2D80, 0x2DDF, "Ethi"),
    (0x2DE0, 0x2DFF, "Cyrl"),
    (0x3005, 0x3007, "Hani"),
    (0x3040, 0x30FF, "Kana"),
    (0x3100, 0x312F, "Bopo"),
    (0x3130, 0x318F, "Hang"),
    (0x31A0, 0x31BF, "Bopo"),
    (0x31F0, 0x31FF, "Kana"),
    (0x3400, 0x4DBF, "Hani"),
    (0x4E00, 0x9FFF, "Hani"),
    (0xA000, 0xA4CF, "Yiii"),
    (0xA500, 0xA63F, "Vaii"),
    (0xA640, 0xA69F, "Cyrl"),
    (0xA720, 0xA7FF, "Latn"),
    (0xA980, 0xA9DF, "Java"),
    (0xAB30, 0xAB6F, "Latn"),
    (0xAC00, 0xD7FF, "Hang"),
    (0xF900, 0xFAFF, "Hani"),
    (0xFB00, 0xFB06, "Latn"),
    (0xFB1D, 0xFB4F, "Hebr"),
    (0xFB50, 0xFDFF, "Arab"),
    (0xFE70, 0xFEFF, "Arab"),
    (0xFF00, 0xFF65, "Latn"),
    (0xFF66, 0xFF9F, "Kana"),
    (0xFFA0, 0xFFDC, "Hang"),
    (0x20000, 0x3134F, "Hani"),
];

/// The script of a letter's block, None outside every block.
fn block(c: char) -> Option<&'static str> {
    let cp = u32::from(c);
    let i = BLOCKS.partition_point(|&(_, hi, _)| hi < cp);
    BLOCKS.get(i).filter(|&&(lo, _, _)| lo <= cp).map(|&(_, _, s)| s)
}

/// The script `text` is written in (module docs): an ISO 15924 code, or `""`.
pub fn script(text: &str) -> &'static str {
    let mut found: Vec<&'static str> = Vec::new();
    for s in text.chars().filter(|c| c.is_alphabetic()).filter_map(block) {
        if !found.contains(&s) {
            found.push(s);
            if found.len() > 2 {
                return "";
            }
        }
    }
    found.sort_unstable();
    match found[..] {
        ["Kana"] => "Jpan",
        [s] => s,
        ["Hani", "Kana"] => "Jpan",
        ["Hang", "Hani"] => "Kore",
        _ => "",
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn blocks_are_ascending_and_disjoint() {
        for w in BLOCKS.windows(2) {
            assert!(w[0].0 <= w[0].1 && w[0].1 < w[1].0, "{:?} {:?}", w[0], w[1]);
        }
    }

    #[test]
    fn scripts() {
        for (text, want) in [
            ("Toronto", "Latn"),
            ("hà nội", "Latn"),
            ("Москва", "Cyrl"),
            ("台北", "Hani"),
            ("臺北101", "Hani"),
            ("東京", "Hani"),
            ("とうきょう", "Jpan"),
            ("東京タワー", "Jpan"),
            ("서울", "Hang"),
            ("서울特別市", "Kore"),
            ("सिक्किम", "Deva"),
            ("சென்னை", "Taml"),
            ("ꕙꔤ", "Vaii"),
            ("القاهرة", "Arab"),
            ("Paris 巴黎", ""),
            ("Moscow Москва 莫斯科", ""),
            ("101", ""),
            ("", ""),
        ] {
            assert_eq!(script(text), want, "{text}");
        }
    }
}
