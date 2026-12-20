//! Reading a search query: the name, the context after a comma ("Springfield, IL", "Paris,
//! France", "Union Station, Toronto"), codes, placewise ids, coordinates typed as text, and the
//! other names location search knows for it (city aliases such as Bangalore, metros such as GTA).
//!
//! What a country, region or city alias *is* comes from the [`Host`] (the reference tables of
//! `placewise.text`); how a query is read is here.

use crate::Error;
use crate::consts::{
    AIRPORT_WORDS, CODE_MAX_CHARS, GENERIC_PREFIXES, GENERIC_SUFFIXES, ID_SEPARATOR, SPACED_CODE_LETTERS,
    WATER_WORDS,
};
use crate::host::Host;
use crate::keys::KeyForm;
use crate::text::{chars, is_decimal, is_digit, is_space, is_upper, is_word, squash, strip, words};

/// A (country alpha-2, admin1 code or None) reading of a context.
pub type Reading = (String, Option<String>);

/// A query read for search. `context` lists the readings of the text after the comma, likeliest
/// first; `context_place` is that text when it names no country or region (a city: "Union
/// Station, Toronto"). `aliases` are (key, reading) of other names of the city (Bombay ->
/// mumbai); `region_ids` the ids of curated regions the name means (GTA -> region:gta);
/// `fallback_keys` the name without generic words ("Peel Region" -> peel); `water_keys` the name
/// without a water word ("Mississippi River" -> mississippi); `trailing` the query read with its
/// last word as context ("Paris TX"). A postcode with a space ("SW1A 1AA") has `code` without it
/// and `code_head`, its first part, to try when the whole code matches nothing. A code with digits
/// beside a context ("75007, France") is `code` too, and `code_in_context`.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Query {
    pub raw: String,
    pub name: String,
    pub key: String,
    pub context: Vec<Reading>,
    pub context_place: Option<String>,
    pub point: Option<(f64, f64)>,
    pub id: Option<String>,
    pub code_like: bool,
    pub aliases: Vec<(String, Reading)>,
    pub region_ids: Vec<String>,
    /// The country (alpha-2) the whole text is a name of in the reference tables, which know names
    /// the packs don't carry ("Taiwan, Province of China").
    pub country: Option<String>,
    pub fallback_keys: Vec<String>,
    pub water_keys: Vec<String>,
    pub trailing: Option<Box<Query>>,
    pub code: Option<String>,
    pub code_head: Option<String>,
    pub code_in_context: bool,
    pub airport: bool,
}

fn city_key(text: &str) -> String {
    KeyForm::default().city_key(text)
}

/// The country `raw` is a name or alias of; codes and short forms are the index's to match.
fn whole_country(raw: &str) -> Option<String> {
    let t = placewise_engine::reference::Reference::get();
    let key = placewise_engine::text::key(raw);
    let code = t.country_by_name.get(&key)?;
    (key.chars().count() > 3).then(|| code.clone())
}

impl Query {
    /// The query for `text`; an error when it is empty.
    pub fn read(text: &str, host: &dyn Host) -> Result<Self, Error> {
        let raw = squash(text);
        if raw.is_empty() {
            return Err(Error::Value(
                "empty query: give a place name, code, id or coordinates".into(),
            ));
        }
        if let Some(point) = coordinates(&raw, host)? {
            return Ok(Self {
                name: raw.clone(),
                key: city_key(&raw),
                point: Some(point),
                raw,
                ..Self::default()
            });
        }
        let ident = identifier(&raw);
        let parts: Vec<&str> = raw.split(',').map(strip).collect();
        let mut name = if parts[0].is_empty() {
            raw.clone()
        } else {
            parts[0].to_string()
        };
        let rest: Vec<&str> = parts[1..].iter().copied().filter(|p| !p.is_empty()).collect();
        let (mut context, mut place) = read_context(&rest, host)?;
        if ident.is_some() && id_like(&raw) {
            name = raw.clone();
            context = Vec::new();
            place = None;
        }
        let country = whole_country(&raw);
        if country.is_some() && raw.contains(',') {
            // "Korea, Republic of": the comma is the name's own
            name = raw.clone();
            context = Vec::new();
            place = None;
        }
        let key = city_key(&name);
        let (mut code, airport) = code_of(&raw);
        let mut head = None;
        if code.is_none() {
            (code, head) = spaced_code(&raw);
        }
        let mut code_in_context = false;
        if code.is_none() && !(context.is_empty() && place.is_none()) && name.chars().any(is_digit) {
            (code, head) = if code_like(&name) {
                (Some(name.clone()), None)
            } else {
                spaced_code(&name)
            };
            code_in_context = code.is_some();
        }
        let trailing = trailing(&raw, &name, &context, place.as_deref(), host)?;
        Ok(Self {
            code_like: code_like(&raw),
            aliases: aliases(&name, &key, host)?,
            country,
            region_ids: host.region_id(&name)?.into_iter().collect(),
            fallback_keys: fallback_keys(&key),
            water_keys: water_keys(&key),
            trailing,
            code,
            code_head: head,
            code_in_context,
            airport,
            raw,
            name,
            key,
            context,
            context_place: place,
            id: ident,
            point: None,
        })
    }
}

fn coordinate_char(c: char) -> bool {
    is_decimal(c) || is_space(c) || ".,;:/°º′″'\"+-−NSEWnsew".contains(c)
}

fn digit_runs(raw: &str) -> usize {
    let mut runs = 0;
    let mut inside = false;
    for c in raw.chars() {
        let d = is_decimal(c);
        if d && !inside {
            runs += 1;
        }
        inside = d;
    }
    runs
}

fn coordinates(raw: &str, host: &dyn Host) -> Result<Option<(f64, f64)>, Error> {
    let looks = raw.contains("://")
        || raw.starts_with("www.")
        || (raw.chars().all(coordinate_char) && digit_runs(raw) >= 2);
    if !looks {
        return Ok(None);
    }
    host.coordinates(raw)
}

/// `[Qq]\d+`
fn qid(raw: &str) -> bool {
    let mut c = raw.chars();
    matches!(c.next(), Some('Q' | 'q')) && {
        let rest = c.as_str();
        !rest.is_empty() && rest.chars().all(is_decimal)
    }
}

/// `[A-Za-z][\w.\-]*:\S+`
fn id_like(raw: &str) -> bool {
    let mut it = raw.chars();
    if !it.next().is_some_and(|c| c.is_ascii_alphabetic()) {
        return false;
    }
    // the scheme runs to the last ':' that leaves a non-empty, space-free rest; any ':' after
    // the scheme's characters must sit in the rest
    let rest = it.as_str();
    for (i, c) in rest.char_indices() {
        if c == ':' {
            let tail = &rest[i + 1..];
            if !tail.is_empty() && !tail.chars().any(is_space) {
                return true;
            }
        }
        if !(is_word(c) || c == '.' || c == '-') {
            return false;
        }
    }
    false
}

fn identifier(raw: &str) -> Option<String> {
    if qid(raw) {
        return Some(format!("wikidata:Q{}", &raw[1..]));
    }
    let after = raw.split_once(ID_SEPARATOR).map_or("", |(_, r)| r);
    (id_like(raw) && !after.starts_with("//")).then(|| raw.to_string())
}

/// (text to match as a code or None, whether the query asks for the airport).
fn code_of(raw: &str) -> (Option<String>, bool) {
    let all: Vec<&str> = words(raw).collect();
    let rest: Vec<&str> = all
        .iter()
        .copied()
        .filter(|w| !AIRPORT_WORDS.contains(&w.to_lowercase().as_str()))
        .collect();
    let airport = rest.len() < all.len();
    let text = rest.join(" ");
    let code = (!text.is_empty() && code_like(&text)).then_some(text);
    (code, airport)
}

/// (code, head) for a postcode written in two parts (`([A-Za-z0-9]{1,5}) ([A-Za-z0-9]{1,4})`)
/// holding a digit, whose first part has a digit or at most SPACED_CODE_LETTERS letters.
fn spaced_code(raw: &str) -> (Option<String>, Option<String>) {
    let Some((head, tail)) = raw.split_once(' ') else {
        return (None, None);
    };
    let alnum =
        |s: &str, most: usize| (1..=most).contains(&s.len()) && s.chars().all(|c| c.is_ascii_alphanumeric());
    if !alnum(head, 5) || !alnum(tail, 4) || !raw.chars().any(is_digit) {
        return (None, None);
    }
    let head_digit = head.chars().any(is_digit);
    if !head_digit && head.len() > SPACED_CODE_LETTERS {
        return (None, None);
    }
    (
        Some(format!("{head}{tail}")),
        head_digit.then(|| head.to_string()),
    )
}

/// Whether the text could be a code (YYZ, M5V, CA-ON, 94105, Q1049470).
pub fn code_like(raw: &str) -> bool {
    if raw.chars().any(is_space) || chars(raw) > CODE_MAX_CHARS {
        return false;
    }
    raw.chars().any(is_digit) || raw.contains('-') || is_upper(raw) || chars(raw) <= 4
}

/// (readings, place): the readings every part agrees on, most specific part first; or the text
/// itself as a place when the parts name no country or region.
fn read_context(parts: &[&str], host: &dyn Host) -> Result<(Vec<Reading>, Option<String>), Error> {
    if parts.is_empty() {
        return Ok((Vec::new(), None));
    }
    let each = parts
        .iter()
        .map(|p| host.readings(p))
        .collect::<Result<Vec<_>, _>>()?;
    if each.iter().any(Vec::is_empty) {
        return Ok((Vec::new(), Some(parts.join(", "))));
    }
    let mut found = each[0].clone();
    for other in &each[1..] {
        let narrowed: Vec<Reading> = found
            .iter()
            .filter(|r| other.iter().any(|o| o.0 == r.0))
            .cloned()
            .collect();
        if !narrowed.is_empty() {
            found = narrowed;
        }
    }
    Ok((dedupe(found), None))
}

/// In order, without repeats (`dict.fromkeys`).
pub fn dedupe<T: PartialEq>(items: Vec<T>) -> Vec<T> {
    let mut out: Vec<T> = Vec::with_capacity(items.len());
    for item in items {
        if !out.contains(&item) {
            out.push(item);
        }
    }
    out
}

fn aliases(name: &str, key: &str, host: &dyn Host) -> Result<Vec<(String, Reading)>, Error> {
    let Some((city, country, admin1)) = host.city_alias(name)? else {
        return Ok(Vec::new());
    };
    let alias = city_key(&city);
    if alias == key {
        return Ok(Vec::new());
    }
    Ok(vec![(alias, (country, admin1))])
}

fn fallback_keys(key: &str) -> Vec<String> {
    let mut found = Vec::new();
    for suffix in GENERIC_SUFFIXES {
        if let Some(head) = key.strip_suffix(suffix).and_then(|h| h.strip_suffix(' ')) {
            found.push(strip(head).to_string());
        }
    }
    for prefix in GENERIC_PREFIXES {
        if let Some(tail) = key.strip_prefix(prefix).and_then(|t| t.strip_prefix(' ')) {
            found.push(strip(tail).to_string());
        }
    }
    dedupe(found)
        .into_iter()
        .filter(|k| !k.is_empty() && k != key)
        .collect()
}

fn water_keys(key: &str) -> Vec<String> {
    let mut found = Vec::new();
    for word in WATER_WORDS {
        if let Some(head) = key.strip_suffix(word).and_then(|h| h.strip_suffix(' ')) {
            found.push(strip(head).to_string());
        }
        if let Some(tail) = key.strip_prefix(word).and_then(|t| t.strip_prefix(' ')) {
            found.push(strip(tail).to_string());
        }
    }
    dedupe(found).into_iter().filter(|k| !k.is_empty()).collect()
}

/// The query with its last word read as a country or region ("Paris TX", "Lyon France"), when
/// there is no comma and that word reads as one; else, after a name of two words or more, as a
/// place ("Union Station Toronto": context_place, tried only when the rest is a known name).
fn trailing(
    raw: &str,
    name: &str,
    context: &[Reading],
    place: Option<&str>,
    host: &dyn Host,
) -> Result<Option<Box<Query>>, Error> {
    if !context.is_empty() || place.is_some() || raw.contains(',') {
        return Ok(None);
    }
    let Some((head, last)) = name.rsplit_once(' ') else {
        return Ok(None);
    };
    if head.is_empty() || !(chars(last) > 3 || is_upper(last)) {
        return Ok(None);
    }
    let found = host.readings(last)?;
    let base = |context, context_place| {
        Some(Box::new(Query {
            raw: raw.to_string(),
            name: head.to_string(),
            key: city_key(head),
            context,
            context_place,
            ..Query::default()
        }))
    };
    if !found.is_empty() {
        return Ok(base(found, None));
    }
    let first_upper = last.chars().next().is_some_and(|c| is_upper(&c.to_string()));
    if head.contains(' ') && first_upper {
        return Ok(base(Vec::new(), Some(last.to_string())));
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_and_codes() {
        assert!(id_like("census:0646870") && id_like("iso:IN-KA") && !id_like("Paris, TX"));
        assert!(!id_like("a:") && !id_like("a: b") && id_like("a:b:c"));
        assert_eq!(identifier("Q1049470").as_deref(), Some("wikidata:Q1049470"));
        assert_eq!(identifier("http://x.org"), None);
        assert!(code_like("YYZ") && code_like("M5V") && code_like("CA-ON") && !code_like("Toronto"));
        assert_eq!(code_of("YYZ airport"), (Some("YYZ".into()), true));
        assert_eq!(
            spaced_code("SW1A 1AA"),
            (Some("SW1A1AA".into()), Some("SW1A".into()))
        );
        assert_eq!(spaced_code("AZ 0100"), (Some("AZ0100".into()), None));
        assert_eq!(spaced_code("Route 66"), (None, None));
        assert_eq!(fallback_keys("peel region"), ["peel"]);
        assert_eq!(fallback_keys("city of toronto"), ["toronto"]);
        assert_eq!(water_keys("mississippi river"), ["mississippi"]);
    }
}
