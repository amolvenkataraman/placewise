//! The script a text is written in, as the name index records it for each entry and search reads
//! it for a query (docs/pack-format.md, "Each entry's languages and script").
//!
//! Coarse, by Unicode block: one ISO 15924 code for a text whose letters are all in one script,
//! `""` for a text with no letters, letters of several, or letters of a script the blocks below
//! do not name (Adlam, Meetei Mayek, Lisu ...: "𞤀𞤣𞤤𞤢𞤥" is `""`, and so is "Imphal ꯏꯝꯐꯥꯜ").
//! Han characters are `Hani` whatever their variant (Simplified or Traditional is a name's tag,
//! not its letters'); kana, with or without Han, are `Jpan`; Hangul with Han is `Kore`. Digits,
//! spaces and punctuation are no letters, nor are the letters every script shares (modifier
//! letters such as the okina, letterlike and mathematical symbols), so "台北101" is `Hani`,
//! "Hawaiʻi" is `Latn`, and "Paris 巴黎" is `""`.

/// Each block's script, ascending and disjoint. A block named `""` holds letters every script
/// shares, which count for none; a letter outside every block is of a script not named here.
const BLOCKS: [(u32, u32, &str); 84] = [
    (0x0000, 0x02AF, "Latn"),
    (0x02B0, 0x036F, ""),
    (0x0370, 0x03FF, "Grek"),
    (0x0400, 0x052F, "Cyrl"),
    (0x0530, 0x058F, "Armn"),
    (0x0590, 0x05FF, "Hebr"),
    (0x0600, 0x06FF, "Arab"),
    (0x0700, 0x074F, "Syrc"),
    (0x0750, 0x077F, "Arab"),
    (0x0780, 0x07BF, "Thaa"),
    (0x07C0, 0x07FF, "Nkoo"),
    (0x0870, 0x08FF, "Arab"),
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
    (0x1AB0, 0x1AFF, ""),
    (0x1B00, 0x1B7F, "Bali"),
    (0x1B80, 0x1BBF, "Sund"),
    (0x1C50, 0x1C7F, "Olck"),
    (0x1C80, 0x1C8F, "Cyrl"),
    (0x1C90, 0x1CBF, "Geor"),
    (0x1D00, 0x1DBF, "Latn"),
    (0x1DC0, 0x1DFF, ""),
    (0x1E00, 0x1EFF, "Latn"),
    (0x1F00, 0x1FFF, "Grek"),
    (0x2000, 0x2BFF, ""),
    (0x2C60, 0x2C7F, "Latn"),
    (0x2D00, 0x2D2F, "Geor"),
    (0x2D30, 0x2D7F, "Tfng"),
    (0x2D80, 0x2DDF, "Ethi"),
    (0x2DE0, 0x2DFF, "Cyrl"),
    (0x3000, 0x3004, ""),
    (0x3005, 0x3007, "Hani"),
    (0x3008, 0x303F, ""),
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
    (0xA700, 0xA71F, ""),
    (0xA720, 0xA7FF, "Latn"),
    (0xA980, 0xA9DF, "Java"),
    (0xA9E0, 0xA9FF, "Mymr"),
    (0xAA60, 0xAA7F, "Mymr"),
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
    (0x10EC0, 0x10EFF, "Arab"),
    (0x116D0, 0x116FF, "Mymr"),
    (0x1AFF0, 0x1B16F, "Kana"),
    (0x1D400, 0x1D7FF, ""),
    (0x1F100, 0x1F1FF, ""),
    (0x20000, 0x3347F, "Hani"),
];

/// A letter outside every block: of a script not named here, which no text reads as.
const UNNAMED: &str = "?";

/// The script of a letter's block: `""` for a shared letter, UNNAMED outside every block.
fn block(c: char) -> &'static str {
    let cp = u32::from(c);
    let i = BLOCKS.partition_point(|&(_, hi, _)| hi < cp);
    BLOCKS
        .get(i)
        .filter(|&&(lo, _, _)| lo <= cp)
        .map_or(UNNAMED, |&(_, _, s)| s)
}

/// The script `text` is written in (module docs): an ISO 15924 code, or `""`.
pub fn script(text: &str) -> &'static str {
    let mut found: Vec<&'static str> = Vec::new();
    for s in text
        .chars()
        .filter(|c| c.is_alphabetic())
        .map(block)
        .filter(|s| !s.is_empty())
    {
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
        [UNNAMED] => "",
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

    /// Planes 2 and 3 hold Han ideographs and, from Unicode 18, Small Seal at U+3D000..U+3FC3F,
    /// a script of its own that the table leaves unnamed. Any other letter there that is not
    /// `Hani` is a Han extension a newer Unicode added past the table's Han range.
    #[test]
    fn every_ideographic_plane_letter_is_han() {
        for c in (0x20000..0x3D000)
            .chain(0x3FC40..=0x3FFFF)
            .filter_map(char::from_u32)
            .filter(|c| c.is_alphabetic())
        {
            assert_eq!(block(c), "Hani", "U+{:X}", u32::from(c));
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
            ("\u{0870}\u{0628}", "Arab"),
            ("\u{10EC5}\u{0628}", "Arab"),
            ("မြန်မာ\u{A9E0}\u{AA60}", "Mymr"),
            ("\u{1B000}\u{1B132}\u{1AFF0}", "Jpan"),
            ("\u{1B001}東京", "Jpan"),
            ("\u{31350}", "Hani"),
            ("\u{323B0}台北", "Hani"),
            ("\u{3D000}", ""),
            ("ma\u{A717}", "Latn"),
            ("Hawaiʻi", "Latn"),
            ("ℂ𝐀ⁱ", ""),
            ("𞤀𞤣𞤤𞤢𞤥", ""),
            ("Imphal ꯏꯝꯐꯥꯜ", ""),
            ("ꓡꓲ Lisu", ""),
            ("Paris 巴黎", ""),
            ("Moscow Москва 莫斯科", ""),
            ("101", ""),
            ("", ""),
        ] {
            assert_eq!(script(text), want, "{text}");
        }
    }
}
