//! Coordinates written as text or a map-site URL (the port of `placewise.geo.coords.parse`):
//! "43.64, -79.39", "43°38′33.2″N 79°23′13.4″W", "N 43° 38.55′ W 79° 23.22′", "43.64N 79.39W",
//! Google Maps and OpenStreetMap links. WGS84 degrees, (lat, lon). Errors carry the Python
//! package's messages. Digits are ASCII (Python's `\d` also takes other scripts' digits).

/// (lat, lon) from free text or a map URL, or why it can't be read.
pub fn parse(text: &str) -> Result<(f64, f64), String> {
    if text.contains("://") || text.starts_with("www.") {
        return parse_url(text);
    }
    if !only_coordinate_words(text) {
        return Err(format!("can't read a coordinate pair from {}", py_repr(text)));
    }
    let tokens = tokens(&text.to_uppercase());
    let letters: Vec<char> = tokens.iter().filter_map(Token::letter).collect();
    let (lat, lon) = if letters.is_empty() {
        let numbers: Vec<f64> = tokens.iter().filter_map(Token::number).collect();
        if ![2, 4, 6].contains(&numbers.len()) {
            return Err(format!("can't read a coordinate pair from {}", py_repr(text)));
        }
        let half = numbers.len() / 2;
        (degrees(&numbers[..half], text)?, degrees(&numbers[half..], text)?)
    } else {
        hemispheres(&tokens, &letters, text)?
    };
    validate(lat, lon)?;
    Ok((lat, lon))
}

/// The words text may have beside its numbers and hemisphere letters.
const WORDS: [&str; 22] = [
    "GEO",
    "N",
    "S",
    "E",
    "W",
    "LAT",
    "LATITUDE",
    "LON",
    "LONG",
    "LNG",
    "LONGITUDE",
    "D",
    "DEG",
    "DEGREE",
    "DEGREES",
    "M",
    "MIN",
    "MINUTES",
    "SEC",
    "SECONDS",
    "GPS",
    "AND",
];

/// Whether every word of `text` is one a written coordinate has. Any other says that its numbers
/// are something else: a postcode ("SW1A 1AA"), an address, a Plus Code, or a hemisphere in a
/// word this doesn't read ("43 Nord").
fn only_coordinate_words(text: &str) -> bool {
    // letters to Unicode, but written for ° ′ ″ here
    let mark = |c: char| matches!(c, 'º' | 'ª' | 'ʹ' | 'ʺ' | 'ʼ' | 'ˈ' | 'ˮ');
    text.split(|c: char| !c.is_alphabetic() || mark(c))
        .filter(|w| !w.is_empty())
        .all(|w| WORDS.contains(&w.to_uppercase().as_str()))
}

/// `coords.validate` for one point.
pub fn validate(lat: f64, lon: f64) -> Result<(), String> {
    if (-90.0..=90.0).contains(&lat) && (-180.0..=180.0).contains(&lon) {
        return Ok(());
    }
    if !(lat.is_finite() && lon.is_finite()) {
        return Err("coordinates must be finite".into());
    }
    Err("latitude must be within ±90 and longitude within ±180".into())
}

#[derive(Debug, Clone, Copy, PartialEq)]
enum Token {
    Letter(char),
    Number(f64),
}

impl Token {
    fn letter(&self) -> Option<char> {
        match self {
            Self::Letter(c) => Some(*c),
            Self::Number(_) => None,
        }
    }

    fn number(&self) -> Option<f64> {
        match self {
            Self::Number(n) => Some(*n),
            Self::Letter(_) => None,
        }
    }
}

/// `-?\d+(?:\.\d+)?` at byte `i` of `s`: its end, if one starts there.
fn number_at(s: &[u8], i: usize) -> Option<usize> {
    let mut j = i;
    if s.get(j) == Some(&b'-') {
        j += 1;
    }
    let start = j;
    while s.get(j).is_some_and(u8::is_ascii_digit) {
        j += 1;
    }
    if j == start {
        return None;
    }
    if s.get(j) == Some(&b'.') && s.get(j + 1).is_some_and(u8::is_ascii_digit) {
        j += 1;
        while s.get(j).is_some_and(u8::is_ascii_digit) {
            j += 1;
        }
    }
    Some(j)
}

/// `(?<![A-Z])[NSEW](?![A-Z])|-?\d+(?:\.\d+)?`, found left to right.
fn tokens(upper: &str) -> Vec<Token> {
    let s = upper.as_bytes();
    let az = |b: Option<&u8>| b.is_some_and(u8::is_ascii_uppercase);
    let mut out = Vec::new();
    let mut i = 0;
    while i < s.len() {
        let b = s[i];
        if matches!(b, b'N' | b'S' | b'E' | b'W') && !(i > 0 && az(s.get(i - 1))) && !az(s.get(i + 1)) {
            out.push(Token::Letter(char::from(b)));
            i += 1;
        } else if let Some(end) = number_at(s, i) {
            out.push(Token::Number(upper[i..end].parse().unwrap_or(f64::NAN)));
            i = end;
        } else {
            i += 1;
        }
    }
    out
}

/// A URL pattern at a byte: the (start, end) of its latitude and longitude.
type Pattern = fn(&[u8], usize) -> Option<(usize, usize, usize, usize)>;

fn parse_url(url: &str) -> Result<(f64, f64), String> {
    let s = url.as_bytes();
    // most specific first: a marker or query point beats the viewport centre
    let patterns: [Pattern; 5] = [query_point, place_pin, osm_marker, viewport, osm_viewport];
    for pattern in patterns {
        if let Some((a, b, c, d)) = (0..s.len()).find_map(|i| pattern(s, i)) {
            let lat: f64 = url[a..b].parse().unwrap_or(f64::NAN);
            let lon: f64 = url[c..d].parse().unwrap_or(f64::NAN);
            validate(lat, lon)?;
            return Ok((lat, lon));
        }
    }
    Err(format!("no coordinates found in URL {}", py_repr(url)))
}

/// A literal at `i`: the byte after it.
fn lit(s: &[u8], i: usize, text: &str) -> Option<usize> {
    s.get(i..)?.starts_with(text.as_bytes()).then_some(i + text.len())
}

/// `-?\d+(?:\.\d+)?` as a capture: (start, end).
fn num(s: &[u8], i: usize) -> Option<(usize, usize)> {
    number_at(s, i).map(|e| (i, e))
}

/// `[?&](?:q|query|ll|center|daddr)=(num),\s*(num)`
fn query_point(s: &[u8], i: usize) -> Option<(usize, usize, usize, usize)> {
    if !matches!(s.get(i), Some(b'?' | b'&')) {
        return None;
    }
    ["q", "query", "ll", "center", "daddr"].iter().find_map(|name| {
        let j = lit(s, i + 1, name)?;
        let j = lit(s, j, "=")?;
        let (a, b) = num(s, j)?;
        let mut k = lit(s, b, ",")?;
        while s
            .get(k)
            .is_some_and(|&c| (c as char).is_ascii_whitespace() || c == 0x0b)
        {
            k += 1;
        }
        let (c, d) = num(s, k)?;
        Some((a, b, c, d))
    })
}

/// `!3d(num)!4d(num)`: Google's place pin.
fn place_pin(s: &[u8], i: usize) -> Option<(usize, usize, usize, usize)> {
    let (a, b) = num(s, lit(s, i, "!3d")?)?;
    let (c, d) = num(s, lit(s, b, "!4d")?)?;
    Some((a, b, c, d))
}

/// `mlat=(num)&mlon=(num)`: OpenStreetMap's marker.
fn osm_marker(s: &[u8], i: usize) -> Option<(usize, usize, usize, usize)> {
    let (a, b) = num(s, lit(s, i, "mlat=")?)?;
    let (c, d) = num(s, lit(s, b, "&mlon=")?)?;
    Some((a, b, c, d))
}

/// `@(num),(num)`: Google's viewport.
fn viewport(s: &[u8], i: usize) -> Option<(usize, usize, usize, usize)> {
    let (a, b) = num(s, lit(s, i, "@")?)?;
    let (c, d) = num(s, lit(s, b, ",")?)?;
    Some((a, b, c, d))
}

/// `#map=\d+(?:\.\d+)?/(num)/(num)`: OpenStreetMap's viewport.
fn osm_viewport(s: &[u8], i: usize) -> Option<(usize, usize, usize, usize)> {
    let j = lit(s, i, "#map=")?;
    if s.get(j) == Some(&b'-') {
        return None;
    }
    let z = number_at(s, j)?;
    let (a, b) = num(s, lit(s, z, "/")?)?;
    let (c, d) = num(s, lit(s, b, "/")?)?;
    Some((a, b, c, d))
}

fn hemispheres(tokens: &[Token], letters: &[char], text: &str) -> Result<(f64, f64), String> {
    let ns = |c: char| c == 'N' || c == 'S';
    if letters.len() != 2 || ns(letters[0]) == ns(letters[1]) {
        return Err(format!(
            "need one N/S and one E/W hemisphere in {}",
            py_repr(text)
        ));
    }
    // "N 43 47" (letter first) or "43 47 N" (letter last): cut the tokens into two groups
    let prefix = matches!(tokens[0], Token::Letter(_));
    let mut groups: Vec<Vec<Token>> = Vec::new();
    let mut current = Vec::new();
    for &t in tokens {
        if let Token::Letter(_) = t {
            if prefix && !current.is_empty() {
                groups.push(std::mem::take(&mut current));
            }
            current.push(t);
            if !prefix {
                groups.push(std::mem::take(&mut current));
            }
        } else {
            current.push(t);
        }
    }
    if !current.is_empty() {
        groups.push(current);
    }
    let (mut lat, mut lon) = (None, None);
    for group in &groups {
        // a group without a letter (numbers after the last one) has none to name it
        let Some(letter) = group.iter().find_map(Token::letter) else {
            return Err(format!("can't read a coordinate pair from {}", py_repr(text)));
        };
        let parts: Vec<f64> = group.iter().filter_map(Token::number).collect();
        let value = degrees(&parts, text)?;
        let signed = if letter == 'S' || letter == 'W' {
            -value.abs()
        } else {
            value.abs()
        };
        if ns(letter) {
            lat = Some(signed);
        } else {
            lon = Some(signed);
        }
    }
    match (lat, lon) {
        (Some(a), Some(b)) => Ok((a, b)),
        _ => Err(format!("can't read a coordinate pair from {}", py_repr(text))),
    }
}

/// Decimal degrees from [deg], [deg, min] or [deg, min, sec]; deg's sign applies to all.
fn degrees(parts: &[f64], text: &str) -> Result<f64, String> {
    if !(1..=3).contains(&parts.len()) {
        return Err(format!("can't read a coordinate from {}", py_repr(text)));
    }
    let (deg, rest) = (parts[0], &parts[1..]);
    if !rest.is_empty() && (deg != deg.trunc() || rest.iter().any(|&x| !(0.0..60.0).contains(&x))) {
        return Err(format!("invalid degrees/minutes/seconds in {}", py_repr(text)));
    }
    // Python's sum(): 0, then each term in order
    let mut sum = 0.0;
    let mut scale = 1.0;
    for &x in rest {
        scale *= 60.0;
        sum += x / scale;
    }
    Ok((deg.abs() + sum).copysign(deg))
}

/// Python's `repr` of a str: single quotes unless the text holds one and no double quote;
/// backslashes, the quote and control characters escaped.
pub fn py_repr(text: &str) -> String {
    let quote = if text.contains('\'') && !text.contains('"') {
        '"'
    } else {
        '\''
    };
    let mut out = String::with_capacity(text.len() + 2);
    out.push(quote);
    for c in text.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c == quote => {
                out.push('\\');
                out.push(c);
            }
            c if (c as u32) < 0x20 || c as u32 == 0x7f => out.push_str(&format!("\\x{:02x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push(quote);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn other_words_are_no_coordinates() {
        for text in [
            "SW1A 1AA",
            "LONDON 1 2",
            "849VCWC8+R9",
            "CWC8+R9 Mountain View",
            "Highway 61 70",
            "43.6 Nord 79.4 Ouest",
            "43.64 north, 79.39 west",
            "東京 1 2",
        ] {
            assert!(parse(text).is_err(), "{text}");
        }
        for text in [
            "lat: 43.64, lon: -79.39",
            "Latitude 43.64 Longitude -79.39",
            "43.64º, -79.39º",
            "43.64 deg -79.39 deg",
            "geo:43.64,-79.39",
        ] {
            assert_eq!(parse(text), Ok((43.64, -79.39)), "{text}");
        }
    }

    #[test]
    fn reads_text_and_urls() {
        assert_eq!(parse("43.64, -79.39"), Ok((43.64, -79.39)));
        assert_eq!(parse("43.64°, -79.39°"), Ok((43.64, -79.39)));
        let (lat, lon) = parse("43°38′33.2″N 79°23′13.4″W").unwrap();
        assert!((lat - 43.642_555).abs() < 1e-5 && (lon + 79.387_055).abs() < 1e-5);
        let (lat, lon) = parse("N 43° 38.55′ W 79° 23.22′").unwrap();
        assert!((lat - 43.6425).abs() < 1e-9 && (lon + 79.387).abs() < 1e-9);
        assert_eq!(parse("43.64N 79.39W"), Ok((43.64, -79.39)));
        assert_eq!(
            parse("https://www.google.com/maps/place/X/@43.6,-79.3,17z/data=!3d43.64!4d-79.39"),
            Ok((43.64, -79.39))
        );
        assert_eq!(
            parse("https://www.openstreetmap.org/#map=12/43.65/-79.38"),
            Ok((43.65, -79.38))
        );
        assert_eq!(
            parse("https://maps.example/?q=1.5,%202"),
            Err("no coordinates found in URL 'https://maps.example/?q=1.5,%202'".into())
        );
        assert_eq!(parse("https://x/?ll=1.5, 2"), Ok((1.5, 2.0)));
        assert!(parse("Paris").is_err());
        assert_eq!(
            parse("91, 0"),
            Err("latitude must be within ±90 and longitude within ±180".into())
        );
        assert_eq!(
            parse("1 2 3"),
            Err("can't read a coordinate pair from '1 2 3'".into())
        );
    }

    #[test]
    fn reprs() {
        assert_eq!(py_repr("a'b"), "\"a'b\"");
        assert_eq!(py_repr("a'\"b"), "'a\\'\"b'");
        assert_eq!(py_repr("x\ny"), "'x\\ny'");
    }
}
