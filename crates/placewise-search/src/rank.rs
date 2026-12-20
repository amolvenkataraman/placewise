//! Ranking candidates: score = match quality x prior x context (docs/search.md, "Ranking").
//!
//! ```text
//! match term    match_score ** MATCH_POWER x the name kind's worth (x FUZZY_FACTOR for typos,
//!               x FUZZY_ALIAS_FACTOR more for typos of an alias, abbreviation or former name);
//!               prefix matches PREFIX_FLOOR + (1 - PREFIX_FLOOR) x match_score instead
//! prior term    PRIOR_FLOOR + (1 - PRIOR_FLOOR) x rank
//! context       "Name, Context": 1 inside the first reading, CONTEXT_LATER_READING inside a later
//!               one, 0 outside (CONTEXT_MISS_FACTOR when nothing at all is inside)
//! near          NEAR_FLOOR + (1 - NEAR_FLOOR) x exp(-km / scale), scale growing with the prior
//! foreign       TRANSLATION_FACTOR for a name in a language outside the query's, and after
//!               every other match (foreign_last)
//! named after   SHADOW_FACTOR for what is named after a place the query also names
//! typing        TYPING_FACILITY_FACTOR for facilities matched by a prefix
//! postal codes  other code matches score just below the best postal code match, and a place or
//!               facility another name of which is that number below it (SHADOW_FACTOR at most)
//! states        SHADOW_FACTOR for a state by another name that a city has too
//! ```
//!
//! Every order is total: equal scores fall back to the prior, then to the pool position, which
//! follows the packs' order and each index's (key, rank, layer, row) order.

use std::cmp::Ordering;
use std::collections::BTreeSet;

use placewise_pack::sphere::haversine_km;

use crate::consts::*;
use crate::host::Where;
use crate::index::Cand;
use crate::query::Reading;
use crate::text::words;

/// Match term x prior term x factor, before context.
pub fn base_score(c: &Cand) -> f64 {
    let m = f64::from(c.match_score).clamp(0.0, 1.0);
    let mut term = if c.prefix {
        PREFIX_FLOOR + (1.0 - PREFIX_FLOOR) * m
    } else {
        libm::pow(m, MATCH_POWER)
    };
    term *= NAME_KIND_WORTH[c.name_kind as usize];
    if c.fuzzy {
        term *= FUZZY_FACTOR;
        if c.name_kind != OFFICIAL {
            term *= FUZZY_ALIAS_FACTOR;
        }
    }
    if c.foreign {
        term *= TRANSLATION_FACTOR;
    }
    let prior = PRIOR_FLOOR + (1.0 - PRIOR_FLOOR) * f64::from(c.rank).clamp(0.0, 1.0);
    term * prior * c.factor
}

/// Per candidate, how well it sits in its context group's readings (`contexts[group]`, likeliest
/// first; group -1: none), from where each candidate is.
pub fn context_factors(pool: &[Cand], contexts: &[Vec<Reading>], wheres: &[Where]) -> Vec<f64> {
    let mut out = vec![1.0; pool.len()];
    for (g, wanted) in contexts.iter().enumerate() {
        let members: Vec<usize> = (0..pool.len()).filter(|&i| pool[i].group == g as i64).collect();
        if members.is_empty() || wanted.is_empty() {
            continue;
        }
        let got: Vec<f64> = members
            .iter()
            .map(|&m| {
                let (country, admin1) = &wheres[m];
                wanted
                    .iter()
                    .position(|(cc, a1)| {
                        country.as_deref() == Some(cc.as_str())
                            && a1.as_ref().is_none_or(|a| admin1.as_deref() == Some(a.as_str()))
                    })
                    .map_or(0.0, |i| if i == 0 { 1.0 } else { CONTEXT_LATER_READING })
            })
            .collect();
        let any = got.iter().any(|&v| v != 0.0);
        for (k, &m) in members.iter().enumerate() {
            out[m] = if any { got[k] } else { CONTEXT_MISS_FACTOR };
        }
    }
    out
}

/// The boost for being near `near`, from each place's extent (its point less its radius); a
/// place's reach grows with its prior.
pub fn near_factor(c: &Cand, near: (f64, f64)) -> f64 {
    let km = (haversine_km(near.0, near.1, c.lat, c.lon) - f64::from(c.radius_km)).max(0.0);
    let reach = (f64::from(c.rank) / NEAR_FULL_REACH_RANK).clamp(0.0, 1.0);
    let scale = (NEAR_SCALE_KM * (reach * reach)).max(NEAR_MIN_SCALE_KM);
    NEAR_FLOOR + (1.0 - NEAR_FLOOR) * libm::exp(-km / scale)
}

/// How well a city near an airport fits as the city it serves: population over distance.
pub fn served_city_score(population: f64, km: f64) -> f64 {
    population / (km + SERVED_CITY_D0_KM)
}

/// Candidate positions by score, best first; equal scores by prior (higher first), then
/// position.
pub fn best_first(scores: &[f64], pool: &[Cand]) -> Vec<usize> {
    let mut order: Vec<usize> = (0..scores.len()).collect();
    order.sort_by(|&a, &b| {
        desc(scores[a], scores[b])
            .then(desc(f64::from(pool[a].rank), f64::from(pool[b].rank)))
            .then(a.cmp(&b))
    });
    order
}

fn desc(a: f64, b: f64) -> Ordering {
    b.total_cmp(&a)
}

/// Every foreign candidate (`Cand::foreign`: matched by a name in a language outside the query's)
/// after every other one that scores, in its own order: a long-tail language's name never beats a
/// place's own name or code, or a name in a language the user wants.
pub fn foreign_last(scores: &mut [f64], pool: &[Cand]) {
    let least = pool
        .iter()
        .zip(scores.iter())
        .filter(|&(c, &s)| !c.foreign && s > 0.0)
        .map(|(_, &s)| s)
        .fold(f64::INFINITY, f64::min);
    let most = pool
        .iter()
        .zip(scores.iter())
        .filter(|(c, _)| c.foreign)
        .map(|(_, &s)| s)
        .fold(0.0, f64::max);
    if !least.is_finite() || most < least {
        return;
    }
    let factor = least / most * FOREIGN_BELOW;
    for (s, c) in scores.iter_mut().zip(pool) {
        if c.foreign {
            *s *= factor;
        }
    }
}

/// One feature matched by several names counts once, by its best score (ties to the earlier).
pub fn best_per_feature(scores: &mut [f64], pool: &[Cand]) {
    let mut order: Vec<usize> = (0..pool.len()).collect();
    let feature = |c: &Cand| (c.pack, c.layer, c.row);
    order.sort_by(|&a, &b| {
        feature(&pool[a])
            .cmp(&feature(&pool[b]))
            .then(desc(scores[a], scores[b]))
            .then(a.cmp(&b))
    });
    for w in 1..order.len() {
        if feature(&pool[order[w]]) == feature(&pool[order[w - 1]]) {
            scores[order[w]] = 0.0;
        }
    }
}

/// `scores` with other code matches after a postal code, facilities after places while typing,
/// and what is named after a place the query also names after it. Only the best
/// SHADOW_CANDIDATES that can shadow or be shadowed are compared by name; key_of(i) is candidate
/// i's matched key.
pub fn namesakes_after(
    scores: &mut [f64],
    pool: &[Cand],
    key_of: impl Fn(usize) -> String,
    typed_word: bool,
) {
    if pool.is_empty() {
        return;
    }
    postal_codes_first(scores, pool);
    numbers_are_postal(scores, pool, &key_of);
    cities_before_states(scores, pool, &key_of);
    for (s, c) in scores.iter_mut().zip(pool) {
        if c.prefix && FACILITY_KINDS.contains(&c.kind) {
            *s *= TYPING_FACILITY_FACTOR;
        }
    }
    // an admin 2 unit too small to shadow, found by its name, neither shadows nor is shadowed: it
    // takes no place among the SHADOW_CANDIDATES compared (the admin 2 packs' many units would
    // crowd out the places a query names while typing)
    let inert = |c: &Cand| (c.kind == ADMIN2 || c.kind == ADMIN3) && c.name_kind != CODE && !shadows(c);
    let mut live: Vec<usize> = (0..pool.len())
        .filter(|&i| scores[i] > 0.0 && !inert(&pool[i]))
        .collect();
    if live.len() < 2 {
        return;
    }
    live.sort_by(|&a, &b| desc(scores[a], scores[b]));
    live.truncate(SHADOW_CANDIDATES);
    let keys: Vec<(usize, String)> = live.iter().map(|&i| (i, key_of(i))).collect();
    for (i, f) in named_after(pool, &keys, typed_word) {
        scores[i] *= f;
    }
}

/// Whether a candidate is a place whose namesakes come after it: a city, county, state, region,
/// neighbourhood or country of rank SHADOW_MIN_RANK or more (an admin 2 unit
/// SHADOW_MIN_RANK_ADMIN2), not found by a code.
fn shadows(c: &Cand) -> bool {
    let least = if c.kind == ADMIN2 || c.kind == ADMIN3 {
        SHADOW_MIN_RANK_ADMIN2
    } else {
        SHADOW_MIN_RANK
    };
    SHADOWING_KINDS.contains(&c.kind) && c.name_kind != CODE && !c.foreign && f64::from(c.rank) >= least
}

/// (candidate, SHADOW_FACTOR) for each compared candidate named after a place the query also
/// matches (docs/search.md, "namesake").
fn named_after(pool: &[Cand], keys: &[(usize, String)], typed_word: bool) -> Vec<(usize, f64)> {
    let is_place = |c: &Cand| SHADOWING_KINDS.contains(&c.kind);
    let place = shadows;
    let named: BTreeSet<&str> = keys
        .iter()
        .filter(|(i, _)| place(&pool[*i]))
        .map(|(_, k)| k.as_str())
        .collect();
    if named.is_empty() {
        return Vec::new();
    }
    let abbreviated: BTreeSet<&str> = keys
        .iter()
        .filter(|(i, _)| place(&pool[*i]) && pool[*i].name_kind == ABBREVIATION)
        .map(|(_, k)| k.as_str())
        .collect();
    let mut out = Vec::new();
    for (i, k) in keys {
        let c = &pool[*i];
        if place(c) {
            continue;
        }
        let hit = if c.name_kind == CODE {
            (typed_word && named.contains(k.as_str()))
                || (abbreviated.contains(k.as_str()) && c.kind != AIRPORT)
        } else if named.contains(k.as_str()) {
            FACILITY_KINDS.contains(&c.kind) || (!is_place(c) && matches!(c.name_kind, ALIAS | ABBREVIATION))
        } else {
            let w: Vec<&str> = words(k).collect();
            !is_place(c) && (1..w.len()).any(|j| named.contains(w[..j].join(" ").as_str()))
        };
        if hit {
            out.push((*i, SHADOW_FACTOR));
        }
    }
    out
}

/// Every code match other than a postal code scores at most CODE_AFTER_POSTAL times the best
/// postal code match ("10001" is a ZIP Code before a railway station's code).
fn postal_codes_first(scores: &mut [f64], pool: &[Cand]) {
    let best = pool
        .iter()
        .zip(scores.iter())
        .filter(|(c, _)| c.name_kind == CODE && c.kind == POSTAL)
        .map(|(_, &s)| s)
        .fold(None, |m: Option<f64>, s| Some(m.map_or(s, |m| m.max(s))));
    let Some(best) = best else { return };
    let cap = best * CODE_AFTER_POSTAL;
    for (s, c) in scores.iter_mut().zip(pool) {
        if c.name_kind == CODE && c.kind != POSTAL {
            *s = s.min(cap);
        }
    }
}

/// What another name of is the postal code asked for comes after it: GeoNames lists "75007" among
/// the names of Paris's 7th arrondissement, whose postal code it is. Compared without how near
/// each is, so the nearest still comes first among codes; SHADOW_FACTOR at most, so near the place
/// its own postal code wins. A place whose own name is a number ("1770", Queensland) keeps its
/// score.
fn numbers_are_postal(scores: &mut [f64], pool: &[Cand], key_of: &impl Fn(usize) -> String) {
    let best = pool
        .iter()
        .zip(scores.iter())
        .filter(|&(c, &s)| c.name_kind == CODE && c.kind == POSTAL && s > 0.0)
        .map(|(c, _)| base_score(c))
        .fold(0.0, f64::max);
    if best == 0.0 {
        return;
    }
    for (i, c) in pool.iter().enumerate() {
        let named = !matches!(c.name_kind, CODE | OFFICIAL) && !c.fuzzy && !c.prefix;
        if named && scores[i] > 0.0 && key_of(i).chars().any(|ch| ch.is_ascii_digit()) {
            scores[i] *= (best / base_score(c) * CODE_AFTER_POSTAL).min(SHADOW_FACTOR);
        }
    }
}

/// A state (admin 1) found only by an alias or a former name comes after a city with that name:
/// "Mysore" is Mysuru, though Karnataka was Mysore State. The city has a rank of
/// CITY_BEFORE_STATE_RANK or more, so a village doesn't take a state's old name.
fn cities_before_states(scores: &mut [f64], pool: &[Cand], key_of: &impl Fn(usize) -> String) {
    let exact = |c: &Cand| c.name_kind != CODE && !c.fuzzy && !c.prefix && !c.foreign;
    let feature = |c: &Cand| (c.pack, c.layer, c.row);
    // a city's other matches score 0 beside its best ([`best_per_feature`]), and still name it
    let found: BTreeSet<_> = (0..pool.len())
        .filter(|&i| pool[i].kind == LOCALITY && scores[i] > 0.0)
        .map(|i| feature(&pool[i]))
        .collect();
    let cities: BTreeSet<String> = (0..pool.len())
        .filter(|&i| {
            let c = &pool[i];
            c.kind == LOCALITY
                && exact(c)
                && found.contains(&feature(c))
                && f64::from(c.rank) >= CITY_BEFORE_STATE_RANK
        })
        .map(key_of)
        .collect();
    if cities.is_empty() {
        return;
    }
    // a state that is also called so itself (Quebec, New York) keeps its place
    let own: BTreeSet<_> = pool
        .iter()
        .filter(|c| c.kind == ADMIN1 && c.name_kind == OFFICIAL && !c.fuzzy && !c.prefix)
        .map(feature)
        .collect();
    for (i, c) in pool.iter().enumerate() {
        let other = c.kind == ADMIN1 && exact(c) && matches!(c.name_kind, ALIAS | FORMER);
        if other && !own.contains(&feature(c)) && cities.contains(&key_of(i)) {
            scores[i] *= SHADOW_FACTOR;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn cand(kind: &str, name_kind: u8, rank: f32, match_score: f32) -> Cand {
        Cand {
            pack: 0,
            entry: 0,
            layer: 0,
            row: 0,
            kind: kind_of(kind),
            rank,
            name_kind,
            match_score,
            lat: 0.0,
            lon: 0.0,
            radius_km: 0.0,
            fuzzy: false,
            prefix: false,
            group: -1,
            factor: 1.0,
            translated: false,
            foreign: false,
        }
    }

    fn kind_of(name: &str) -> u8 {
        PLACE_KINDS.iter().position(|k| *k == name).unwrap() as u8
    }

    fn score(m: f32, rank: f32) -> f64 {
        base_score(&cand("locality", OFFICIAL, rank, m))
    }

    fn close(a: f64, b: f64) -> bool {
        (a - b).abs() < 1e-9
    }

    #[test]
    fn exact_beats_prefix_and_big_beats_small() {
        assert!(score(1.0, 0.5) > score(1.0, 0.2) && score(1.0, 0.5) > score(0.6, 0.9));
        assert!(score(1.0, 0.85) > 2.0 * score(1.0, 0.3));
        assert!(close(score(1.0, 0.0), PRIOR_FLOOR));
    }

    #[test]
    fn typos_and_alternate_names_are_worth_less() {
        let exact = score(1.0, 0.5);
        let mut typo = cand("locality", OFFICIAL, 0.5, 1.0);
        typo.fuzzy = true;
        assert!(base_score(&typo) < exact);
        assert!(base_score(&cand("locality", ALIAS, 0.5, 1.0)) < exact);
        assert_eq!(base_score(&cand("locality", CODE, 0.5, 1.0)), exact);
        let (mut t, mut a) = (
            cand("locality", OFFICIAL, 0.7, 5.0 / 6.0),
            cand("locality", ALIAS, 0.7, 5.0 / 6.0),
        );
        t.fuzzy = true;
        a.fuzzy = true;
        assert!(close(
            base_score(&a),
            base_score(&t) * NAME_KIND_WORTH[ALIAS as usize] * FUZZY_ALIAS_FACTOR
        ));
        // "Colaba": the Mumbai neighbourhood before Cuiaba, one letter from its alias Culaba
        let mut cuiaba = cand("locality", ALIAS, 0.683, 5.0 / 6.0);
        cuiaba.fuzzy = true;
        assert!(score(1.0, 0.2) > base_score(&cuiaba));
    }

    #[test]
    fn prefixes_rank_by_prior() {
        let typed = |m: f32, r: f32| {
            let mut c = cand("locality", OFFICIAL, r, m);
            c.prefix = true;
            base_score(&c)
        };
        // "Mississ": Mississauga (7 of 11, a big city) over Mississagi (7 of 10, a small park)
        assert!(typed(7.0 / 11.0, 0.7) > typed(7.0 / 10.0, 0.5));
        assert!(close(typed(1.0, 0.5), score(1.0, 0.5)));
    }

    #[test]
    fn context_readings() {
        let mut pool = vec![cand("locality", OFFICIAL, 0.5, 1.0); 4];
        for c in &mut pool {
            c.group = 0;
        }
        let s = |v: &str| Some(v.to_string());
        let wheres = vec![
            (s("US"), s("IL")),
            (s("IL"), None),
            (s("US"), s("MO")),
            (None, None),
        ];
        let contexts = vec![vec![("US".to_string(), s("IL")), ("IL".to_string(), None)]];
        assert_eq!(
            context_factors(&pool, &contexts, &wheres),
            [1.0, CONTEXT_LATER_READING, 0.0, 0.0]
        );
        let nothing = vec![vec![("FR".to_string(), None)]];
        assert_eq!(
            context_factors(&pool[..2], &nothing, &wheres),
            [CONTEXT_MISS_FACTOR; 2]
        );
        pool[0].group = -1;
        let fr = vec![(s("US"), None), (s("FR"), None)];
        assert_eq!(context_factors(&pool[..2], &nothing, &fr), [1.0, 1.0]);
    }

    #[test]
    fn near_reaches_with_the_prior() {
        let at = |lat: f64, lon: f64, radius: f32, rank: f32| {
            let mut c = cand("locality", OFFICIAL, rank, 1.0);
            (c.lat, c.lon, c.radius_km) = (lat, lon, radius);
            c
        };
        let near = (42.37, -71.11);
        assert!(close(near_factor(&at(42.37, -71.11, 0.0, 0.8), near), 1.0));
        assert!((near_factor(&at(52.2, 0.12, 0.0, 0.8), near) - NEAR_FLOOR).abs() < 0.01);
        assert!(close(near_factor(&at(45.0, -71.11, 400.0, 0.8), near), 1.0));
        // "Kora" near Bengaluru: Koramangala (0.2, 3 km) before Koratagere (0.4, 80 km)
        let blr = (12.97, 77.59);
        let (town, hood) = (
            near_factor(&at(13.69, 77.59, 0.0, 0.4), blr),
            near_factor(&at(12.94, 77.62, 0.0, 0.2), blr),
        );
        let big = near_factor(&at(13.69, 77.59, 0.0, NEAR_FULL_REACH_RANK as f32), blr);
        assert!(town < big - 0.25 && hood > 0.75);
    }

    #[test]
    fn ties_break_by_prior_then_position() {
        let pool = [0.1, 0.0, 0.5].map(|r| cand("locality", OFFICIAL, r, 1.0));
        assert_eq!(best_first(&[1.0, 2.0, 1.0], &pool), [1, 2, 0]);
        assert_eq!(best_first(&[1.0, 1.0], &pool[..2]), [0, 1]);
    }

    #[test]
    fn served_city_weighs_population_by_distance() {
        assert!(served_city_score(870_000.0, 21.0) > served_city_score(1_000_000.0, 47.0));
        assert!(served_city_score(2_700_000.0, 22.0) > served_city_score(720_000.0, 5.0));
    }

    fn named(pool: &[Cand], keys: &[Option<&str>], word: bool) -> Vec<f64> {
        let keys: Vec<(usize, String)> = keys
            .iter()
            .enumerate()
            .filter_map(|(i, k)| k.map(|k| (i, k.to_string())))
            .collect();
        let mut out = vec![1.0; pool.len()];
        for (i, f) in named_after(pool, &keys, word) {
            out[i] = f;
        }
        out
    }

    #[test]
    fn what_is_named_after_a_place_comes_after_it() {
        let s = SHADOW_FACTOR;
        // "Richmond": a city, a station and a university known so, a park whose alias it is, a
        // river officially called it, and a prefix match not compared
        let pool = [
            cand("locality", OFFICIAL, 0.7, 1.0),
            cand("station", OFFICIAL, 0.8, 1.0),
            cand("university", ALIAS, 0.85, 1.0),
            cand("park", ALIAS, 0.8, 1.0),
            cand("water", OFFICIAL, 0.6, 1.0),
            cand("station", OFFICIAL, 0.9, 1.0),
        ];
        let r = Some("richmond");
        assert_eq!(
            named(&pool, &[r, r, r, r, r, None], true),
            [1.0, s, s, s, 1.0, 1.0]
        );
        // a hamlet called Times Square leaves the landmark alone; so does another name
        let small = [
            cand("locality", OFFICIAL, 0.2, 1.0),
            cand("landmark", OFFICIAL, 0.9, 1.0),
        ];
        assert_eq!(named(&small, &[Some("times square"); 2], true), [1.0, 1.0]);
        let big = [
            cand("locality", OFFICIAL, 0.6, 1.0),
            cand("landmark", OFFICIAL, 0.9, 1.0),
        ];
        assert_eq!(
            named(&big, &[Some("times square"), Some("madison square garden")], true),
            [1.0, 1.0]
        );
        // "San Fran": the city before the zoo, airport and bay named after it
        let sf = [
            cand("locality", OFFICIAL, 0.7, 1.0),
            cand("park", OFFICIAL, 0.9, 1.0),
            cand("airport", OFFICIAL, 0.9, 1.0),
            cand("water", OFFICIAL, 0.8, 1.0),
            cand("park", OFFICIAL, 0.9, 1.0),
        ];
        let keys = [
            Some("san francisco"),
            Some("san francisco zoo"),
            Some("san francisco international airport"),
            Some("san francisco bay"),
            Some("san franciscan hills"),
        ];
        assert_eq!(named(&sf, &keys, true), [1.0, s, s, s, 1.0]);
    }

    #[test]
    fn a_code_reads_as_the_place_when_typed_as_a_word_or_abbreviated() {
        let s = SHADOW_FACTOR;
        // "Goa": the state over Genoa's airport code GOA; in capitals the code is meant
        let goa = [
            cand("admin1", OFFICIAL, 0.8, 1.0),
            cand("locality", CODE, 0.85, 1.0),
            cand("airport", CODE, 0.8, 1.0),
        ];
        let k = [Some("goa"); 3];
        assert_eq!(named(&goa, &k, true), [1.0, s, s]);
        assert_eq!(named(&goa, &k, false), [1.0, 1.0, 1.0]);
        // "SF": San Francisco's abbreviation over a station's code; an airport code stays the airport's
        let sf = [
            cand("locality", ABBREVIATION, 0.8, 1.0),
            cand("station", CODE, 0.85, 1.0),
            cand("airport", CODE, 0.8, 1.0),
        ];
        assert_eq!(named(&sf, &k, false), [1.0, s, 1.0]);
        // "YYZ": Toronto by its airport code doesn't push the airport down
        let yyz = [cand("locality", CODE, 0.8, 1.0), cand("airport", CODE, 0.85, 1.0)];
        assert_eq!(named(&yyz, &k[..2], false), [1.0, 1.0]);
        // "Ber": a unit of the admin 2 packs' flat rank (0.45, its size unknown) leaves BER,
        // Berlin's airport code, alone; a county ranked 0.5 or more by its population doesn't
        let ber = [
            cand("admin2", OFFICIAL, 0.45, 1.0),
            cand("airport", CODE, 0.9, 1.0),
        ];
        assert_eq!(named(&ber, &k[..2], true), [1.0, 1.0]);
        let county = [
            cand("admin2", OFFICIAL, 0.6, 1.0),
            cand("airport", CODE, 0.9, 1.0),
        ];
        assert_eq!(named(&county, &k[..2], true), [1.0, s]);
        // "Gran": nor does such a unit put Gran Paradiso National Park after it
        let gran = [
            cand("admin2", OFFICIAL, 0.45, 1.0),
            cand("park", OFFICIAL, 0.5, 1.0),
        ];
        assert_eq!(
            named(&gran, &[Some("gran"), Some("gran paradiso")], true),
            [1.0, 1.0]
        );
    }

    #[test]
    fn a_translation_counts_less_and_names_no_place() {
        // "Atlanta": the Atlantic by its Northern Sami name "Atlánta" (a names pack's) after the
        // city by its own; and a county by a Czech alias "Yellowstone" leaves the park alone
        let city = cand("locality", OFFICIAL, 0.66, 1.0);
        let mut ocean = cand("water", OFFICIAL, 0.97, 1.0);
        ocean.translated = true;
        ocean.foreign = true;
        assert!(base_score(&ocean) < base_score(&city));
        let mut county = cand("admin2", ALIAS, 0.6, 1.0);
        county.translated = true;
        county.foreign = true;
        let park = cand("park", OFFICIAL, 0.9, 1.0);
        assert_eq!(
            named(
                &[county, park],
                &[Some("yellowstone"), Some("yellowstone national park")],
                true
            ),
            [1.0, 1.0]
        );
    }

    #[test]
    fn small_admin2_units_take_no_place_among_those_compared() {
        // "Gan" while typing: more admin 2 units of the flat rank than are compared, all above
        // the small town called Gan; the town still puts GAN, the airport code, after it
        let mut pool = vec![cand("admin2", OFFICIAL, 0.45, 1.0); SHADOW_CANDIDATES];
        pool.push(cand("locality", OFFICIAL, 0.33, 1.0));
        pool.push(cand("airport", CODE, 0.8, 1.0));
        let mut s = vec![0.5; SHADOW_CANDIDATES];
        s.extend([0.4, 0.6]);
        let n = pool.len();
        namesakes_after(
            &mut s,
            &pool,
            |i| {
                if i >= n - 2 {
                    "gan".into()
                } else {
                    format!("gan{i}")
                }
            },
            true,
        );
        assert_eq!(s[n - 1], 0.6 * SHADOW_FACTOR);
    }

    #[test]
    fn postal_codes_and_typing() {
        // "10001": the ZIP Code before a railway station whose code is 10001
        let pool = [
            cand("postal_code", CODE, 0.5, 1.0),
            cand("station", CODE, 0.5, 1.0),
            cand("station", OFFICIAL, 0.5, 1.0),
        ];
        let mut s = [0.3, 0.8, 0.5];
        postal_codes_first(&mut s, &pool);
        assert_eq!(s, [0.3, 0.3 * CODE_AFTER_POSTAL, 0.5]);
        let mut alone = [0.8, 0.5];
        postal_codes_first(&mut alone, &pool[1..]);
        assert_eq!(alone, [0.8, 0.5]);
        // "Toro": Toron (a famous castle) after Toronto while typing
        let mut typed = [
            cand("locality", OFFICIAL, 0.5, 1.0),
            cand("building", OFFICIAL, 0.5, 1.0),
            cand("building", OFFICIAL, 0.5, 1.0),
        ];
        typed[0].prefix = true;
        typed[1].prefix = true;
        let mut s = [1.0, 1.0, 1.0];
        namesakes_after(&mut s, &typed, |i| format!("k{i}"), true);
        assert_eq!(s, [1.0, TYPING_FACILITY_FACTOR, 1.0]);
    }

    #[test]
    fn a_number_is_a_postal_code_first() {
        // "75007": France's postal code before the Paris arrondissement GeoNames lists it for
        let pool = [
            cand("postal_code", CODE, 0.2, 1.0),
            cand("locality", ALIAS, 0.8, 1.0),
            cand("locality", OFFICIAL, 0.3, 1.0), // a place called 1770 is not its postal code
        ];
        let before: Vec<f64> = pool.iter().map(base_score).collect();
        let mut s = before.clone();
        numbers_are_postal(&mut s, &pool, &|_| "75007".into());
        assert_eq!((s[0], s[2]), (before[0], before[2]));
        assert!(s[1] < s[0]);
        // a word that is a code ("ALEX") is no number, and a code out of context (0) doesn't count
        let mut word = before.clone();
        numbers_are_postal(&mut word, &pool, &|_| "alex".into());
        assert_eq!(word, before);
        let mut out = [0.0, before[1], before[2]];
        numbers_are_postal(&mut out, &pool, &|_| "75007".into());
        assert_eq!(out, [0.0, before[1], before[2]]);
    }

    #[test]
    fn a_citys_former_name_comes_before_a_states() {
        let mut pool = [
            cand("admin1", ALIAS, 0.74, 1.0),    // Karnataka, Mysore State until 1973
            cand("locality", FORMER, 0.71, 1.0), // Mysuru
        ];
        let before: Vec<f64> = pool.iter().map(base_score).collect();
        assert!(before[0] > before[1]);
        let run = |pool: &[Cand]| {
            let mut s: Vec<f64> = pool.iter().map(base_score).collect();
            cities_before_states(&mut s, pool, &|_| "mysore".into());
            s
        };
        let s = run(&pool);
        assert!(s[0] < s[1] && s[1] == before[1]);
        // also where the city's best match is another name of it (Mysuru, by the alias table)
        let (mut by_alias, mut city) = (pool.to_vec(), pool[1]);
        city.name_kind = OFFICIAL;
        by_alias[1].row = 7;
        by_alias.push(Cand { row: 7, ..city });
        let mut s = [before[0], 0.0, before[1]];
        cities_before_states(&mut s, &by_alias, &|i| ["mysore", "mysore", "mysuru"][i].into());
        assert!(s[0] < s[2]);
        // a state called so itself keeps its score, and a village doesn't take a state's old name
        pool[1].rank = 0.3;
        assert_eq!(run(&pool)[0], before[0]);
        pool[1].rank = 0.71;
        pool[0].name_kind = OFFICIAL;
        assert_eq!(run(&pool)[0], base_score(&pool[0]));
    }

    #[test]
    fn foreign_names_come_after_every_other_match() {
        // "Poo": the United States by its Vai name after Pune, Poole and the rest; among foreign
        // names, the order stays
        let mut usa = cand("country", OFFICIAL, 1.0, 1.0);
        usa.translated = true;
        usa.foreign = true;
        let mut other = usa;
        other.rank = 0.5;
        let pool = [
            usa,
            cand("locality", OFFICIAL, 0.8, 0.6),
            cand("locality", OFFICIAL, 0.4, 0.5),
            other,
        ];
        let mut s = [0.9, 0.6, 0.3, 0.5];
        foreign_last(&mut s, &pool);
        assert_eq!(s[1..3], [0.6, 0.3]);
        assert!(s[0] < 0.3 && s[3] < s[0] && s[0] == 0.9 * 0.3 / 0.9 * FOREIGN_BELOW);
        // a name in a wanted language (translated, not foreign) keeps its score
        let mut fr = usa;
        fr.foreign = false;
        let mut s = [0.9, 0.6];
        foreign_last(&mut s, &[fr, pool[1]]);
        assert_eq!(s, [0.9, 0.6]);
        // with nothing else, foreign names stay as they are
        let mut s = [0.9, 0.5];
        foreign_last(&mut s, &[usa, other]);
        assert_eq!(s, [0.9, 0.5]);
        // and a foreign name counts less, and names no namesake after it
        assert!(base_score(&usa) < base_score(&fr));
        assert!(!shadows(&usa) && shadows(&fr));
    }

    #[test]
    fn one_feature_counts_once() {
        let mut pool = [cand("locality", OFFICIAL, 0.5, 1.0); 3];
        pool[2].row = 1;
        let mut s = [0.5, 0.7, 0.4];
        best_per_feature(&mut s, &pool);
        assert_eq!(s, [0.0, 0.7, 0.4]);
    }
}
