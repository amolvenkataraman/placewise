//! Labels (docs/naming.md, "Labels"): the parts a label is made of ([`Composed::parts`]) and their
//! text, written as their script does ([`written`]): "<name>, <admin1>, <country>" with repeats
//! dropped, where <name> is the locality (style "locality") or the city (style "city"), each
//! falling back to the other; a sublocality that is the city score's place, which the locality
//! itself was without the municipal unit ([`SUBLOCALITY_LEADS`]), comes before the locality
//! ("Göreme, Nevşehir, Türkiye"), and the city follows a locality that is only a part of it
//! ("Sumur Bandung, Bandung, Jawa Barat, Indonesia"; [`Leading`]); in a national or state park "<name>, <park>" when the point is in
//! or beside <name>, else the park alone; in a national forest (or another park that takes in
//! whole towns) outside every town "<forest>, <admin1>, <country>"; a template formats any field
//! instead. Far offshore "Offshore, 15 km S of Toronto"; on water
//! "On Lake Ontario" ([`phrase`]).
//!
//! [`compose`] reads plain names, so the Python overrides' relabel composes with the same rule.

use crate::consts::{
    ADMIN2_LAYER, ADMIN3_LAYER, ADMIN4_LAYER, COMPASS_POINTS, MUNICIPALITIES_LAYER, PARK_LABEL_LOCAL_KM,
    PARK_LABEL_MAX_TIER, PARK_LABEL_SKIP_DESIGNATIONS, WATER_AIRBORNE_M, WATER_ON_WORD, WATER_OVER_HEIGHT_M,
    WATER_OVER_WORD, WATER_THE, WATER_THE_PREFIXES, WATER_THE_SUFFIXES, WATER_THE_TYPES,
};
use crate::naming::rules::same_name;

/// The place fields a label reads, in [`Fields::places`]' order (as `Result` has them, but for
/// admin3, added last so no index moves).
pub const PLACE_FIELDS: [&str; 9] = [
    "country",
    "admin1",
    "admin2",
    "city",
    "locality",
    "sublocality",
    "borough",
    "postal",
    "admin3",
];
pub const COUNTRY: usize = 0;
pub const ADMIN1: usize = 1;
pub const CITY: usize = 3;
pub const LOCALITY: usize = 4;
pub const SUBLOCALITY: usize = 5;
/// How `Result.sources` ends for a sublocality that comes before the locality in a label.
const SUBLOCALITY_LEADS: &str = ":score";
/// The layers of a country's own units, which name a locality only as its municipalities.
const UNIT_LAYERS: [&str; 4] = [ADMIN2_LAYER, ADMIN3_LAYER, ADMIN4_LAYER, MUNICIPALITIES_LAYER];
/// How the id of a place the world pack's cities have begins.
const CITIES_ID: &str = "geonames:";

/// What a template may name besides the place fields.
const REGION: &str = "region";
const WITHIN: &str = "within";
const AIRPORT: &str = "airport";
const WATER: &str = "water";
/// A disputed area's name, on ground that no country and no place names.
const DISPUTED: &str = "disputed";

/// A place field's name, point and distance (a park label leads with a place only where the point
/// is in or beside it, and with a city only where its point is in the park).
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Named<'a> {
    pub name: &'a str,
    pub point: Option<(f64, f64)>,
    /// km from the point to the place (`Result.matches`): 0 inside it, None when unknown
    pub km: Option<f64>,
}

impl Named<'_> {
    /// Whether the point is in the place or within [`PARK_LABEL_LOCAL_KM`] of it; an unknown
    /// distance counts as near (the place was named without a measure, as before).
    fn local(&self) -> bool {
        self.km.is_none_or(|km| km <= PARK_LABEL_LOCAL_KM)
    }
}

/// A park the point is in, as the label rule reads it.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Park<'a> {
    pub name: &'a str,
    pub tier: Option<i64>,
    pub designation: Option<&'a str>,
    /// (south, west, north, east); west > east across the antimeridian
    pub bbox: Option<[f64; 4]>,
}

/// Which names a label by locality puts before the state's, from where the answer's fields come
/// from: false, false for every answer no municipal unit decided.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Leading {
    /// the sublocality comes before the locality: it is the city score's place
    pub sublocality_leads: bool,
    /// the city comes after the locality: a municipal unit decided them
    pub city_follows: bool,
    /// the city is itself a unit that no town is named after (Lombok Utara, a regency)
    pub city_is_unit: bool,
}

impl Leading {
    /// From `Result.sources` of the sublocality, the locality and the city.
    pub fn of([sublocality, locality, city]: [Option<&str>; 3], city_is_unit: bool) -> Self {
        let by_unit = |source: Option<&str>| {
            let layer = source.and_then(|s| s.rsplit_once(':')?.0.rsplit_once('/'));
            layer.is_some_and(|(_, l)| UNIT_LAYERS.contains(&l))
        };
        Self {
            sublocality_leads: sublocality.is_some_and(|s| s.ends_with(SUBLOCALITY_LEADS)),
            city_follows: by_unit(locality) || by_unit(city),
            city_is_unit,
        }
    }

    /// The same from a Result's own values: the city's id tells what it is, and the first field of
    /// the label as it was (`label_parts`) that the sublocality led it, since a rename cites its
    /// rule as the source.
    pub fn read(sources: [Option<&str>; 3], city_id: Option<&str>, first_part: Option<&str>) -> Self {
        let mut leading = Self::of(sources, city_id.is_some_and(|id| !id.starts_with(CITIES_ID)));
        leading.sublocality_leads |= first_part == Some(PLACE_FIELDS[SUBLOCALITY]);
        leading
    }
}

/// A Result's fields as a label reads them: None where a field is empty.
#[derive(Clone, Debug, Default)]
pub struct Fields<'a> {
    pub places: [Option<Named<'a>>; 9],
    pub leading: Leading,
    /// the country's English name, whatever language the label is in
    pub country_en: Option<&'a str>,
    /// the first (smallest) region's name
    pub region: Option<&'a str>,
    /// the parks the point is in, most significant first
    pub within: Vec<Park<'a>>,
    pub airport: Option<&'a str>,
    pub water: Option<&'a str>,
    /// the disputed area's name, for ground nothing else names (Scarborough Shoal)
    pub disputed: Option<&'a str>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
enum Piece {
    Text(String),
    /// a field of [`PLACE_FIELDS`] or a template-only name
    Field(String),
}

/// A label template: text with `{field}` placeholders; `{{` and `}}` stand for braces. A name
/// no field has formats as nothing.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Template(Vec<Piece>);

impl Template {
    /// The template `text`, or why it can't be one. Python's other format features (conversions
    /// `!r`, format specs `:>10`, attributes `.upper`, indexes `[0]`, positional fields `{}`) are
    /// refused.
    pub fn parse(text: &str) -> Result<Self, String> {
        let mut pieces = Vec::new();
        let mut literal = String::new();
        let mut chars = text.chars().peekable();
        while let Some(c) = chars.next() {
            match c {
                '{' if chars.peek() == Some(&'{') => {
                    chars.next();
                    literal.push('{');
                }
                '}' if chars.peek() == Some(&'}') => {
                    chars.next();
                    literal.push('}');
                }
                '}' => return Err(format!("label template {text:?}: a single '}}' (write '}}}}')")),
                '{' => {
                    let mut name = String::new();
                    loop {
                        match chars.next() {
                            Some('}') => break,
                            Some(c @ ('{' | '.' | '[' | ']' | '!' | ':')) => {
                                return Err(format!(
                                    "label template {text:?}: {c:?} in a field: only {{field}} \
                                     placeholders are supported (no conversions, format specs, \
                                     attributes or indexes)"
                                ));
                            }
                            Some(c) => name.push(c),
                            None => return Err(format!("label template {text:?}: an unclosed '{{'")),
                        }
                    }
                    if name.is_empty() || name.chars().all(|c| c.is_ascii_digit()) {
                        return Err(format!(
                            "label template {text:?}: positional fields are not supported, name one"
                        ));
                    }
                    if !literal.is_empty() {
                        pieces.push(Piece::Text(std::mem::take(&mut literal)));
                    }
                    pieces.push(Piece::Field(name));
                }
                c => literal.push(c),
            }
        }
        if !literal.is_empty() {
            pieces.push(Piece::Text(literal));
        }
        Ok(Self(pieces))
    }
}

/// A label: the text to show, and the names it is made of, each with the Result's field it is the
/// name of, smallest place first. An application that lays names out its own way reads the parts
/// and never takes the text apart.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Composed {
    pub text: String,
    /// (a field of [`PLACE_FIELDS`], "within", "region", "airport", "water" or "disputed", name).
    /// Empty for a text no field names: offshore, or one an override rule gives.
    pub parts: Vec<(&'static str, String)>,
}

impl Composed {
    /// A text that names none of the Result's fields.
    pub fn text(text: String) -> Self {
        Self {
            text,
            parts: Vec::new(),
        }
    }

    /// One field's name alone.
    pub fn one(field: &'static str, name: &str) -> Self {
        Self::of(vec![(field, name.to_string())])
    }

    fn of(parts: Vec<(&'static str, String)>) -> Self {
        let names: Vec<&str> = parts.iter().map(|(_, n)| n.as_str()).collect();
        Self {
            text: written(&names),
            parts,
        }
    }
}

/// Names, smallest place first, as one line of text. Names all in Chinese characters or kana are
/// written as addresses are in China, Taiwan, Hong Kong, Macao and Japan: the largest first,
/// nothing between them ("加拿大安大略省多伦多"; libaddressinput's `fmt` of CN, TW, HK and JP, and
/// the UPU's addressing guides). Any others: smallest first, with ", ". One name in another script
/// ("Toronto") makes the whole line the latter, since unseparated scripts run together.
pub fn written(names: &[&str]) -> String {
    if names.len() > 1 && names.iter().all(|n| is_han_kana(n)) {
        return names.iter().rev().copied().collect();
    }
    names.join(", ")
}

/// Whether every letter of `name` is a Chinese character or kana, and one is.
fn is_han_kana(name: &str) -> bool {
    let han_kana = |c: char| {
        matches!(u32::from(c),
            0x3005..=0x3007 | 0x3040..=0x30FF | 0x31F0..=0x31FF | 0x3400..=0x4DBF | 0x4E00..=0x9FFF
            | 0xF900..=0xFAFF | 0x2_0000..=0x3_FFFF)
    };
    name.chars().any(han_kana) && name.chars().all(|c| han_kana(c) || !c.is_alphabetic())
}

/// Whether every letter of `name` is a Latin one.
fn is_latin(name: &str) -> bool {
    name.chars()
        .all(|c| !c.is_alphabetic() || matches!(u32::from(c), 0..=0x24F | 0x1E00..=0x1EFF))
}

/// How labels are composed (LabelSettings).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Label {
    /// true: the locality leads ("locality"); false: the city ("city")
    pub by_locality: bool,
    /// a national or state park names the label (ignored with a template)
    pub parks: bool,
    pub template: Option<Template>,
}

impl Default for Label {
    fn default() -> Self {
        Self {
            by_locality: true,
            parks: true,
            template: None,
        }
    }
}

/// The label of a point on land (or in territorial waters).
pub fn compose(settings: &Label, f: &Fields<'_>) -> Composed {
    let (city, locality) = (
        f.places[CITY].map(|p| (PLACE_FIELDS[CITY], p)),
        f.places[LOCALITY].map(|p| (PLACE_FIELDS[LOCALITY], p)),
    );
    let first = if settings.by_locality {
        (locality, city)
    } else {
        (city, locality)
    };
    if let Some(template) = &settings.template {
        return format(template, f);
    }
    let smaller = f.places[SUBLOCALITY]
        .filter(|p| settings.by_locality && f.leading.sublocality_leads && !p.name.is_empty())
        .map(|p| (PLACE_FIELDS[SUBLOCALITY], p));
    if let Some((park, lived_in)) = label_park(&f.within).filter(|_| settings.parks) {
        if !lived_in {
            // "Yosemite Valley, Yosemite National Park"
            let local = smaller.filter(|(_, p)| p.local() && !same_name(p.name, park.name));
            return match local.or_else(|| park_local(first, &park)) {
                Some((field, local)) if !same_name(local.name, park.name) => {
                    Composed::of(vec![(field, local.name.into()), (WITHIN, park.name.into())])
                }
                _ => Composed::one(WITHIN, park.name),
            };
        }
        // in a national forest: the town the point is in or beside, else the forest
        // ("Eldorado National Forest, California, United States")
        let town = [first.0, first.1]
            .into_iter()
            .flatten()
            .find(|(_, p)| !p.name.is_empty() && p.local());
        let forest = Named {
            name: park.name,
            ..Named::default()
        };
        let smaller = smaller.filter(|(_, p)| p.local() && town.is_some());
        return plain(
            before_state(smaller, Some(town.unwrap_or((WITHIN, forest))), f),
            f,
        );
    }
    let label = plain(before_state(smaller, first.0.or(first.1), f), f);
    match f.disputed {
        Some(name) if label.parts.is_empty() && !name.is_empty() => Composed::one(DISPUTED, name),
        _ => label,
    }
}

/// The one or two names before the state's: the smaller place that leads (if any) and the town, or
/// the town and the city it is a part of. Never all three, which would be a line of four places
/// before the country: beside a city the smaller place is left out, since people write the town
/// ("Serdivan, Adapazarı", not Kazımpaşa); beside a city that is only a unit (a regency, which has
/// no town of its name) the town is, a district people write least ("Gili Trawangan, Lombok
/// Utara", not Pemenang).
fn before_state<'a>(
    smaller: Option<Town<'a>>,
    town: Option<Town<'a>>,
    f: &Fields<'a>,
) -> [Option<Town<'a>>; 2] {
    // named as the town is in this language: once, as the town
    let smaller = smaller.filter(|(_, s)| town.is_none_or(|(_, t)| !same_name(s.name, t.name)));
    match (smaller, city_after(town, f)) {
        (None, city) => [town, city],
        (Some(_), Some(city)) if !f.leading.city_is_unit => [town, Some(city)],
        (Some(s), Some(city)) if !same_name(s.1.name, city.1.name) => [Some(s), Some(city)],
        (smaller, _) => [smaller, town],
    }
}

/// The city, where a municipal unit decided that `town` is only a part of it; None where the label
/// has its name anyway, as the town's, the state's or the country's ("Hoàn Kiếm, Hà Nội, Việt Nam").
/// A name with more words is another place's: "Sumur Bandung, Bandung", "Colombo, Colombo District".
fn city_after<'a>(town: Option<Town<'a>>, f: &Fields<'a>) -> Option<Town<'a>> {
    let (field, town) = town.filter(|_| f.leading.city_follows)?;
    let city = f.places[CITY].filter(|c| !c.name.is_empty())?;
    let has_its_name = |k: usize| f.places[k].is_some_and(|p| same_name(p.name, city.name));
    let said = [LOCALITY, ADMIN1, COUNTRY].into_iter().any(has_its_name);
    (field == PLACE_FIELDS[LOCALITY] && !town.name.is_empty() && !said).then_some((PLACE_FIELDS[CITY], city))
}

/// The names, admin 1 and country, consecutive repeats dropped.
fn plain(names: [Option<Town<'_>>; 2], f: &Fields<'_>) -> Composed {
    let mut parts: Vec<(&'static str, String)> = Vec::with_capacity(4);
    let country = f.places[COUNTRY];
    // an admin 1 that is the whole country (Natural Earth's Antarctica, Gibraltar, Monaco) often has
    // only the English name where the country has the label's language: still a repeat
    let admin1 = f.places[ADMIN1].filter(|a| country.is_none() || Some(a.name) != f.country_en);
    let of = |k: usize, p: Option<Named<'_>>| p.map(|p| (PLACE_FIELDS[k], p.name.to_string()));
    let [first, second] = names.map(|n| n.map(|(field, p)| (field, p.name.to_string())));
    for p in [first, second, of(ADMIN1, admin1), of(COUNTRY, country)]
        .into_iter()
        .flatten()
    {
        if !p.1.is_empty() && parts.last().is_none_or(|last| last.1 != p.1) {
            parts.push(p);
        }
    }
    Composed::of(parts)
}

/// A template's text, and the fields it named that have a name, in its order.
fn format(template: &Template, f: &Fields<'_>) -> Composed {
    let name = |i: usize| f.places[i].map_or("", |p| p.name);
    let place = |k: usize| (PLACE_FIELDS[k], name(k));
    let value = |field: &str| -> (&'static str, &str) {
        match field {
            "locality" if name(LOCALITY).is_empty() => place(CITY),
            "city" if name(CITY).is_empty() => place(LOCALITY),
            REGION => (REGION, f.region.unwrap_or("")),
            WITHIN => (WITHIN, f.within.first().map_or("", |p| p.name)),
            AIRPORT => (AIRPORT, f.airport.unwrap_or("")),
            WATER => (WATER, f.water.unwrap_or("")),
            _ => PLACE_FIELDS
                .iter()
                .position(|&k| k == field)
                .map_or(("", ""), place),
        }
    };
    let mut text = String::new();
    let mut parts = Vec::new();
    for piece in &template.0 {
        match piece {
            Piece::Text(t) => text.push_str(t),
            Piece::Field(k) => {
                let (field, name) = value(k);
                text.push_str(name);
                if !name.is_empty() {
                    parts.push((field, name.to_string()));
                }
            }
        }
    }
    let kept: Vec<&str> = text.split(',').map(str::trim).filter(|p| !p.is_empty()).collect();
    Composed {
        text: kept.join(", "),
        parts,
    }
}

/// The park a label names, and whether it takes in whole towns: the most significant national or
/// state level park the point is in that doesn't (a national park), else the most significant
/// one that does (a national forest); else None.
pub fn label_park<'a>(within: &[Park<'a>]) -> Option<(Park<'a>, bool)> {
    let mut lived_in = None;
    for park in within {
        match park.tier {
            Some(t) if t <= PARK_LABEL_MAX_TIER => {}
            _ => break, // most significant first: nothing later qualifies
        }
        if park
            .designation
            .is_some_and(|d| PARK_LABEL_SKIP_DESIGNATIONS.contains(&d))
        {
            lived_in.get_or_insert(*park);
        } else {
            return Some((*park, false));
        }
    }
    lived_in.map(|park| (park, true))
}

/// A city or locality, and which of the two fields it is.
type Town<'a> = (&'static str, Named<'a>);

/// The place a park label leads with: the style's own field, else the other one, each only where
/// the point is in or beside it ([`Named::local`]), and the other one only when its point lies in
/// the park's box (a town far outside the park would mislead); None: the park alone.
fn park_local<'a>(names: (Option<Town<'a>>, Option<Town<'a>>), park: &Park<'_>) -> Option<Town<'a>> {
    if let Some(first) = names.0.filter(|(_, p)| !p.name.is_empty() && p.local()) {
        return Some(first);
    }
    let second = names.1.filter(|(_, p)| !p.name.is_empty() && p.local())?;
    match (second.1.point, park.bbox) {
        (Some((lat, lon)), Some(bbox)) => bbox_contains(bbox, lat, lon).then_some(second),
        _ => second.1.km.is_some().then_some(second), // measured near, the box unknown
    }
}

/// Whether a box (south, west, north, east; edges included) holds a point.
pub fn bbox_contains([south, west, north, east]: [f64; 4], lat: f64, lon: f64) -> bool {
    let in_lon = if west <= east {
        lon >= west && lon <= east
    } else {
        lon >= west || lon <= east
    };
    lat >= south && lat <= north && in_lon
}

/// "15 km", "8.4 km".
pub fn km_text(km: f64) -> String {
    if km >= 10.0 {
        format!("{km:.0} km")
    } else {
        format!("{km:.1} km")
    }
}

const COMPASS: [&str; COMPASS_POINTS] = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];

/// The compass word of a bearing in degrees ("NE").
pub fn compass(bearing: f64) -> &'static str {
    let sector = (bearing.rem_euclid(360.0) / (360.0 / COMPASS_POINTS as f64)).round_ties_even();
    COMPASS[(sector as usize) % COMPASS_POINTS]
}

/// The opposite compass word ("SW" for "NE").
pub fn opposite(word: &str) -> &str {
    match COMPASS.iter().position(|&w| w == word) {
        Some(i) => COMPASS[(i + COMPASS_POINTS / 2) % COMPASS_POINTS],
        None => word,
    }
}

/// How a point relates to water it is on.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum OnWater {
    On,
    Over,
}

/// ON or OVER for a point `altitude_m` above mean sea level (NaN: not given) on water whose
/// surface is `surface_m` above it (NaN: unknown): OVER from WATER_OVER_HEIGHT_M above the
/// surface, or where the surface is unknown from WATER_AIRBORNE_M.
pub fn on_water(altitude_m: f64, surface_m: f64) -> OnWater {
    let over = if altitude_m.is_nan() {
        false
    } else if !surface_m.is_nan() {
        altitude_m - surface_m >= WATER_OVER_HEIGHT_M
    } else {
        altitude_m >= WATER_AIRBORNE_M
    };
    if over { OnWater::Over } else { OnWater::On }
}

/// The label of a point on water: [`phrase`] for an English name, any other language's name alone
/// ("北冰洋"), which no English words may lead. `name_en`: the water's English name, None where no
/// names table says (a stored name in Latin letters is taken as English).
pub fn on_water_label(how: OnWater, name: &str, name_en: Option<&str>, kind: &str) -> Composed {
    let mut out = Composed::one(WATER, name);
    if name_en.map_or_else(|| is_latin(name), |en| en == name) {
        out.text = phrase(how, name, kind);
    }
    out
}

/// "On Lake Tahoe", "On the North Atlantic Ocean", "Over Lake Ontario". `kind`: the water's
/// `type` ("ocean", "lake"; "" unknown).
pub fn phrase(how: OnWater, name: &str, kind: &str) -> String {
    let word = match how {
        OnWater::Over => WATER_OVER_WORD,
        OnWater::On => WATER_ON_WORD,
    };
    format!("{word} {}{name}", article(name, kind))
}

/// A water label ([`phrase`], with what may follow it) after override rules renamed something: None
/// when `label` isn't one naming the water (`name` now, or one of its `aliases`, where a rename
/// puts the old name). It still names the water, by its new name, whatever else was renamed.
pub fn rephrase(label: &str, name: &str, aliases: &[String]) -> Option<String> {
    if label == name || aliases.iter().any(|a| !a.is_empty() && a == label) {
        return Some(name.to_string()); // a name alone, in another language than English
    }
    let (word, rest) = label.split_once(' ')?;
    if word != WATER_ON_WORD && word != WATER_OVER_WORD {
        return None;
    }
    let the = format!("{WATER_THE} ");
    let after = |old: &str, article: &str| {
        let tail = rest.strip_prefix(article)?.strip_prefix(old)?;
        (!old.is_empty() && (tail.is_empty() || tail.starts_with(", "))).then_some(tail)
    };
    if after(name, "").or_else(|| after(name, &the)).is_some() {
        return Some(label.to_string());
    }
    aliases.iter().find_map(|old| {
        let (article, tail) = match (after(old, ""), after(old, &the)) {
            (Some(tail), _) => (article(name, ""), tail),
            (None, Some(tail)) if name.to_lowercase().starts_with(&the) => (String::new(), tail),
            (None, tail) => (the.clone(), tail?),
        };
        Some(format!("{word} {article}{name}{tail}"))
    })
}

/// "the " where English puts it before the name, else "".
fn article(name: &str, kind: &str) -> String {
    if name.to_lowercase().starts_with(&format!("{WATER_THE} ")) {
        return String::new();
    }
    // a second name in parentheses takes no article ("the Persian Gulf (Arabian Gulf)")
    let name = name.split_once(" (").map_or(name, |(first, _)| first);
    if WATER_THE_TYPES.contains(&kind)
        || WATER_THE_SUFFIXES.iter().any(|s| name.ends_with(s))
        || WATER_THE_PREFIXES.iter().any(|s| name.starts_with(s))
    {
        return format!("{WATER_THE} ");
    }
    String::new()
}

/// The tzdb name of the nautical zone of a longitude: 15-degree bands centred on multiples of 15
/// degrees, UTC+n east (Etc/GMT-n: POSIX's inverted sign), a point on a band's edge going east,
/// clamped to UTC-12 .. UTC+12 at the antimeridian.
pub fn nautical_zone(lon: f64) -> String {
    let hours = ((lon + 7.5) / 15.0).floor().clamp(-12.0, 12.0) as i64;
    if hours == 0 {
        "Etc/GMT".to_string()
    } else {
        format!("Etc/GMT{:+}", -hours)
    }
}

/// Python's `round(x, 3)`: the nearest of the decimal numbers with 3 places, read back.
pub fn round3(x: f64) -> f64 {
    if !x.is_finite() {
        return x;
    }
    format!("{x:.3}").parse().unwrap_or(x)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn named(name: &str) -> Option<Named<'_>> {
        Some(Named {
            name,
            point: None,
            km: None,
        })
    }

    /// A place `km` from the point (0: the point is in it).
    fn at_km(name: &str, km: f64) -> Option<Named<'_>> {
        Some(Named {
            name,
            point: None,
            km: Some(km),
        })
    }

    fn park<'a>(name: &'a str, tier: i64, designation: Option<&'a str>) -> Park<'a> {
        Park {
            name,
            tier: Some(tier),
            designation,
            bbox: None,
        }
    }

    fn fields<'a>(locality: Option<Named<'a>>, city: Option<Named<'a>>) -> Fields<'a> {
        let mut f = Fields::default();
        f.places[COUNTRY] = named("United States");
        f.places[ADMIN1] = named("New York");
        f.places[LOCALITY] = locality;
        f.places[CITY] = city;
        f
    }

    #[test]
    fn the_scores_place_in_a_municipal_unit_leads() {
        let leads = |source| Leading::of([source, None, None], false).sublocality_leads;
        assert!(leads(Some("world/cities:score")));
        assert!(!leads(Some("world/cities:inside")) && !leads(None));
        let (s, by_city) = (
            Label::default(),
            Label {
                by_locality: false,
                ..Label::default()
            },
        );
        let mut f = fields(at_km("Nevşehir", 0.0), at_km("Nevşehir", 0.0));
        f.places[ADMIN1] = named("Nevşehir");
        f.places[COUNTRY] = named("Türkiye");
        f.places[SUBLOCALITY] = at_km("Göreme", 0.4);
        assert_eq!(compose(&s, &f).text, "Nevşehir, Türkiye"); // another place near is no lead
        f.leading.sublocality_leads = true;
        let label = compose(&s, &f);
        assert_eq!(label.text, "Göreme, Nevşehir, Türkiye");
        assert_eq!(label.parts[0], ("sublocality", "Göreme".into()));
        assert_eq!(label.parts[1], ("locality", "Nevşehir".into()));
        assert_eq!(compose(&by_city, &f).text, "Nevşehir, Türkiye");
        // in a park, as the locality does: only beside the place, and not the park again
        f.within = vec![park("Kapadokya", 1, None)];
        assert_eq!(compose(&s, &f).text, "Göreme, Kapadokya");
        f.places[SUBLOCALITY] = at_km("Göreme", 5.5);
        assert_eq!(compose(&s, &f).text, "Nevşehir, Kapadokya");
        f.places[SUBLOCALITY] = at_km("Kapadokya", 0.4);
        assert_eq!(compose(&s, &f).text, "Nevşehir, Kapadokya");
    }

    #[test]
    fn the_city_follows_a_unit_that_is_a_part_of_it() {
        let by = |locality, city| Leading::of([None, Some(locality), Some(city)], false).city_follows;
        assert!(by("idn/admin3:polygon", "idn/admin3:polygon") && by("override:mine", "x/admin2:nearest"));
        assert!(by("xx/municipalities:derived", "override:mine"));
        assert!(
            !by("world/cities:score", "world/cities:score") && !by("usa/places:polygon", "override:mine")
        );
        let read = |id, first| Leading::read([None; 3], Some(id), first);
        assert!(read("codab:ID5203", None).city_is_unit && !read("geonames:1650357", None).city_is_unit);
        assert!(
            read("x", Some("sublocality")).sublocality_leads && !read("x", Some("city")).sublocality_leads
        );

        let (s, by_city) = (
            Label::default(),
            Label {
                by_locality: false,
                ..Label::default()
            },
        );
        let place = |locality: &'static str, city: &'static str, state: &'static str| {
            let mut f = fields(at_km(locality, 0.0), at_km(city, 0.0));
            f.places[ADMIN1] = named(state);
            f.places[COUNTRY] = named("Indonesia");
            f.leading.city_follows = true;
            f
        };
        let mut f = place("Sumur Bandung", "Cimahi", "Jawa Barat");
        let label = compose(&s, &f);
        assert_eq!(label.text, "Sumur Bandung, Cimahi, Jawa Barat, Indonesia");
        assert_eq!(label.parts[1], ("city", "Cimahi".into()));
        assert_eq!(compose(&by_city, &f).text, "Cimahi, Jawa Barat, Indonesia");
        f.leading.city_follows = false; // any other answer's label is the locality's, as it was
        assert_eq!(compose(&s, &f).text, "Sumur Bandung, Jawa Barat, Indonesia");
        // the town's, the state's or the country's own name isn't said twice; one with more words is another's
        for (locality, city, state, want) in [
            (
                "Semarang Selatan",
                "Semarang",
                "Jawa Tengah",
                "Semarang Selatan, Semarang, Jawa Tengah, Indonesia",
            ),
            ("Siak", "Siak", "Riau", "Siak, Riau, Indonesia"),
            ("Hoàn Kiếm", "Ha Noi", "Hà Nội", "Hoàn Kiếm, Hà Nội, Indonesia"),
            (
                "Pasar Baru",
                "Indonesia",
                "Jakarta",
                "Pasar Baru, Jakarta, Indonesia",
            ),
            (
                "Kaduwela",
                "Colombo",
                "Colombo District",
                "Kaduwela, Colombo, Colombo District, Indonesia",
            ),
            (
                "Pasaman",
                "Pasaman Barat",
                "Sumatera Barat",
                "Pasaman, Pasaman Barat, Sumatera Barat, Indonesia",
            ),
            ("Kuta", "", "Bali", "Kuta, Bali, Indonesia"),
        ] {
            assert_eq!(compose(&s, &place(locality, city, state)).text, want);
        }
        // largest first in Chinese characters
        let mut f = place("区", "市", "省");
        f.places[COUNTRY] = named("国");
        assert_eq!(compose(&s, &f).text, "国省市区");
        // no locality: the city once
        f.places[LOCALITY] = None;
        assert_eq!(compose(&s, &f).text, "国省市");
        // in a park the park stands for the rest, in a forest the town's label is the town's
        let mut f = place("Kuta", "Badung", "Bali");
        f.within = vec![park("Taman", 1, None)];
        assert_eq!(compose(&s, &f).text, "Kuta, Taman");
        f.within = vec![park("Taman", 1, Some(PARK_LABEL_SKIP_DESIGNATIONS[0]))];
        assert_eq!(compose(&s, &f).text, "Kuta, Badung, Bali, Indonesia");
        f.places[LOCALITY] = at_km("Kuta", 9.0);
        f.places[CITY] = at_km("Badung", 9.0);
        assert_eq!(compose(&s, &f).text, "Taman, Bali, Indonesia");
    }

    #[test]
    fn a_label_never_has_the_smaller_place_the_town_and_the_city() {
        let s = Label::default();
        let mut f = fields(at_km("Serdivan", 0.0), at_km("Adapazarı", 0.0));
        f.places[ADMIN1] = named("Sakarya");
        f.places[COUNTRY] = named("Türkiye");
        f.places[SUBLOCALITY] = at_km("Kazımpaşa", 1.0);
        f.leading = Leading {
            sublocality_leads: true,
            city_follows: true,
            city_is_unit: false,
        };
        assert_eq!(compose(&s, &f).text, "Serdivan, Adapazarı, Sakarya, Türkiye");
        f.leading.city_is_unit = true;
        let label = compose(&s, &f);
        assert_eq!(label.text, "Kazımpaşa, Adapazarı, Sakarya, Türkiye");
        assert_eq!((label.parts[0].0, label.parts[1].0), ("sublocality", "city"));
        // a smaller place with the town's name is the town
        f.places[SUBLOCALITY] = at_km("SERDIVAN", 1.0);
        let label = compose(&s, &f);
        assert_eq!(label.text, "Serdivan, Adapazarı, Sakarya, Türkiye");
        assert_eq!(label.parts[0].0, "locality");
        f.places[SUBLOCALITY] = at_km("Kazımpaşa", 1.0);
        // where the city isn't named, there is room for the town
        f.places[CITY] = at_km("Sakarya", 0.0);
        assert_eq!(compose(&s, &f).text, "Kazımpaşa, Serdivan, Sakarya, Türkiye");
        f.places[CITY] = at_km("Kazımpaşa", 0.0);
        assert_eq!(compose(&s, &f).text, "Kazımpaşa, Serdivan, Sakarya, Türkiye");
    }

    #[test]
    fn plain_labels_drop_repeats_and_fall_back() {
        let s = Label::default();
        assert_eq!(
            compose(&s, &fields(named("New York"), None)).text,
            "New York, United States"
        );
        assert_eq!(
            compose(&s, &fields(None, named("Brooklyn"))).text,
            "Brooklyn, New York, United States"
        );
        // an empty name leads to nothing (the first field that is set decides)
        assert_eq!(
            compose(&s, &fields(named(""), named("Brooklyn"))).text,
            "New York, United States"
        );
        // an admin 1 under the country's English name repeats it in any language
        let mut f = Fields::default();
        f.places[COUNTRY] = named("南极洲");
        f.places[ADMIN1] = named("Antarctica");
        assert_eq!(compose(&s, &f).text, "Antarctica, 南极洲");
        f.country_en = Some("Antarctica");
        assert_eq!(compose(&s, &f).text, "南极洲");
        f.places[COUNTRY] = None;
        assert_eq!(compose(&s, &f).text, "Antarctica");
        let city = Label {
            by_locality: false,
            ..Label::default()
        };
        assert_eq!(
            compose(&city, &fields(named("Queens"), named("New York City"))).text,
            "New York City, New York, United States"
        );
    }

    #[test]
    fn parks_name_the_label() {
        let mut f = fields(named("Yosemite Valley"), None);
        let park = Park {
            name: "Yosemite National Park",
            tier: Some(1),
            designation: None,
            bbox: Some([37.0, -120.0, 38.0, -119.0]),
        };
        f.within = vec![park];
        let s = Label::default();
        assert_eq!(compose(&s, &f).text, "Yosemite Valley, Yosemite National Park");
        f.places[LOCALITY] = None;
        assert_eq!(compose(&s, &f).text, "Yosemite National Park");
        f.places[CITY] = Some(Named {
            name: "Wawona",
            point: Some((37.5, -119.6)),
            km: None,
        });
        assert_eq!(compose(&s, &f).text, "Wawona, Yosemite National Park");
        f.places[CITY] = named("Yosemite national park");
        assert_eq!(compose(&s, &f).text, "Yosemite National Park");
        let plain = "Yosemite national park, New York, United States";
        f.within[0].designation = Some("National Forest");
        assert_eq!(compose(&s, &f).text, plain);
        f.within[0].designation = None;
        f.within[0].tier = Some(3);
        assert_eq!(compose(&s, &f).text, plain);
    }

    #[test]
    fn a_park_label_leads_only_with_a_place_the_point_is_in_or_beside() {
        let s = Label::default();
        // Yosemite's backcountry: Yosemite Valley is 24 km away, so the park stands alone
        let mut f = fields(None, at_km("Yosemite Valley", 23.6));
        f.within = vec![park("Yosemite National Park", 1, None)];
        assert_eq!(compose(&s, &f).text, "Yosemite National Park");
        f.places[LOCALITY] = at_km("Tuolumne Meadows", 12.0);
        assert_eq!(compose(&s, &f).text, "Yosemite National Park");
        // within PARK_LABEL_LOCAL_KM of a place known by its point, or inside one
        f.places[LOCALITY] = at_km("Tuolumne Meadows", 4.9);
        assert_eq!(compose(&s, &f).text, "Tuolumne Meadows, Yosemite National Park");
        f.places[LOCALITY] = at_km("Tuolumne Meadows", 5.1);
        assert_eq!(compose(&s, &f).text, "Yosemite National Park");
        f.places[LOCALITY] = at_km("Wawona", 0.0);
        assert_eq!(compose(&s, &f).text, "Wawona, Yosemite National Park");
        // the city leads when the locality is far and the city near
        f.places[LOCALITY] = at_km("Tuolumne Meadows", 12.0);
        f.places[CITY] = at_km("Yosemite Valley", 1.0);
        assert_eq!(compose(&s, &f).text, "Yosemite Valley, Yosemite National Park");
    }

    #[test]
    fn a_national_forest_names_the_label_outside_towns() {
        let s = Label::default();
        let forest = park("Eldorado National Forest", 2, Some("National Forest"));
        let pollock = |km| at_km("Pollock Pines", km);
        // 18 km east of Pollock Pines and in no town: the forest, then the state and country
        let mut f = fields(pollock(17.8), pollock(17.8));
        f.places[ADMIN1] = named("California");
        f.within = vec![forest];
        assert_eq!(
            compose(&s, &f).text,
            "Eldorado National Forest, California, United States"
        );
        let city = Label {
            by_locality: false,
            ..Label::default()
        };
        assert_eq!(
            compose(&city, &f).text,
            "Eldorado National Forest, California, United States"
        );
        // in a town inside the forest, or beside one: the town, as anywhere else
        let plain = "Pollock Pines, California, United States";
        for km in [0.0, 4.9] {
            f.places[LOCALITY] = pollock(km);
            f.places[CITY] = pollock(km);
            assert_eq!(compose(&s, &f).text, plain);
        }
        // unknown distances keep the town
        f.places[LOCALITY] = named("Pollock Pines");
        f.places[CITY] = named("Pollock Pines");
        assert_eq!(compose(&s, &f).text, plain);
        f.places[LOCALITY] = pollock(17.8);
        f.places[CITY] = pollock(17.8);
        // a national or state park inside the forest names the label first
        f.within = vec![park("Sly Park", 2, Some("State Park")), forest];
        assert_eq!(compose(&s, &f).text, "Sly Park");
        // a regional park inside it (listed after the forest, most significant first): the forest
        f.within = vec![forest, park("Jenkinson Lake", 3, Some("Recreation Area"))];
        assert_eq!(
            compose(&s, &f).text,
            "Eldorado National Forest, California, United States"
        );
        // other lived-in designations alike; a forest of tier 3 names nothing
        f.within = vec![park("Naturpark Altmühltal", 2, Some("Nature Park"))];
        assert_eq!(
            compose(&s, &f).text,
            "Naturpark Altmühltal, California, United States"
        );
        f.within = vec![park("Eldorado National Forest", 3, Some("National Forest"))];
        assert_eq!(compose(&s, &f).text, "Pollock Pines, California, United States");
        // label.parks = false: the plain rule
        f.within = vec![forest];
        let off = Label {
            parks: false,
            ..Label::default()
        };
        assert_eq!(compose(&off, &f).text, "Pollock Pines, California, United States");
    }

    #[test]
    fn templates() {
        let t = |s: &str| Template::parse(s).unwrap();
        let mut f = fields(None, named("Toronto"));
        f.within = vec![Park {
            name: "High Park",
            ..Park::default()
        }];
        let s = |template| Label {
            template: Some(template),
            ..Label::default()
        };
        assert_eq!(
            compose(&s(t("{locality} ({country})")), &f),
            Composed {
                text: "Toronto (United States)".into(),
                parts: vec![("city", "Toronto".into()), ("country", "United States".into())],
            }
        );
        assert_eq!(
            compose(&s(t("{within}, {borough}, , {nothing}, {admin1}")), &f).text,
            "High Park, New York"
        );
        assert_eq!(compose(&s(t("{{{city}}}")), &f).text, "{Toronto}");
        for bad in [
            "{city!r}",
            "{city:>9}",
            "{city.upper}",
            "{city[0]}",
            "{}",
            "{0}",
            "{city",
            "a}b",
        ] {
            assert!(Template::parse(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn chinese_and_japanese_names_are_written_largest_first() {
        assert_eq!(written(&["多伦多", "安大略省", "加拿大"]), "加拿大安大略省多伦多");
        assert_eq!(
            written(&["トロント", "オンタリオ州", "カナダ"]),
            "カナダオンタリオ州トロント"
        );
        // one name in another script, or any other script: as in English
        assert_eq!(
            written(&["Toronto", "安大略省", "加拿大"]),
            "Toronto, 安大略省, 加拿大"
        );
        assert_eq!(written(&["서울특별시", "대한민국"]), "서울특별시, 대한민국");
        assert_eq!(written(&["多伦多"]), "多伦多");
        assert_eq!(written(&[]), "");
        let mut f = Fields::default();
        f.places[CITY] = named("多伦多");
        f.places[ADMIN1] = named("安大略省");
        f.places[COUNTRY] = named("加拿大");
        let label = compose(&Label::default(), &f);
        assert_eq!(label.text, "加拿大安大略省多伦多");
        // the parts stay smallest first, whatever the text does
        let parts = [("city", "多伦多"), ("admin1", "安大略省"), ("country", "加拿大")];
        assert_eq!(label.parts, parts.map(|(k, n)| (k, n.to_string())));
    }

    #[test]
    fn a_disputed_area_names_ground_nothing_else_names() {
        let mut f = Fields {
            disputed: Some("Scarborough Shoal"),
            ..Fields::default()
        };
        let s = Label::default();
        assert_eq!(compose(&s, &f), Composed::one("disputed", "Scarborough Shoal"));
        f.places[COUNTRY] = named("Philippines");
        assert_eq!(compose(&s, &f), Composed::one("country", "Philippines"));
    }

    #[test]
    fn a_water_label_is_english_only_for_an_english_name() {
        let on = |name, en, kind| on_water_label(OnWater::On, name, en, kind);
        assert_eq!(
            on("Arctic Ocean", Some("Arctic Ocean"), "ocean").text,
            "On the Arctic Ocean"
        );
        assert_eq!(
            on("北冰洋", Some("Arctic Ocean"), "ocean"),
            Composed::one("water", "北冰洋")
        );
        assert_eq!(
            on("lac Ontario", Some("Lake Ontario"), "lake").text,
            "lac Ontario"
        );
        assert_eq!(on("Lake Ontario", None, "lake").text, "On Lake Ontario");
        assert_eq!(on("日本海", None, "sea").text, "日本海");
        assert_eq!(
            phrase(OnWater::On, "Persian Gulf (Arabian Gulf)", "gulf"),
            "On the Persian Gulf (Arabian Gulf)"
        );
        assert_eq!(
            rephrase("北冰洋", "新名", &["北冰洋".into()]).as_deref(),
            Some("新名")
        );
    }

    #[test]
    fn words_and_zones() {
        assert_eq!(compass(0.0), "N");
        assert_eq!(compass(22.5), "N"); // half to even, as NumPy's rint
        assert_eq!(compass(67.5), "E");
        assert_eq!(compass(359.0), "N");
        assert_eq!(opposite("NE"), "SW");
        assert_eq!(km_text(15.4), "15 km");
        assert_eq!(km_text(8.44), "8.4 km");
        let zones: Vec<String> = [0.0, 150.0, -150.0, 179.9, -179.9, 7.5, -7.6]
            .into_iter()
            .map(nautical_zone)
            .collect();
        assert_eq!(
            zones,
            [
                "Etc/GMT",
                "Etc/GMT-10",
                "Etc/GMT+10",
                "Etc/GMT-12",
                "Etc/GMT+12",
                "Etc/GMT-1",
                "Etc/GMT+1"
            ]
        );
        assert_eq!(
            phrase(OnWater::On, "North Atlantic Ocean", "ocean"),
            "On the North Atlantic Ocean"
        );
        assert_eq!(phrase(OnWater::Over, "Lake Ontario", "lake"), "Over Lake Ontario");
        assert_eq!(phrase(OnWater::On, "The Solent", "strait"), "On The Solent");
        assert_eq!(on_water(f64::NAN, 75.0), OnWater::On);
        assert_eq!(on_water(1_997.0, 1_897.0), OnWater::Over);
        assert_eq!(on_water(5_000.0, f64::NAN), OnWater::On);
        assert_eq!(on_water(9_000.0, f64::NAN), OnWater::Over);
        assert_eq!(round3(1.23456), 1.235);
        assert_eq!(round3(2.0004999), 2.0);
    }
}
