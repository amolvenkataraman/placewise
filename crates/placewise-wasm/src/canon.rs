//! The canonical corpus (#13, `docs/determinism.md`): fixed queries answered by a [`Session`],
//! written as canonical JSON lines, and the SHA-256 of those bytes. Every platform must give
//! the same hash.
//!
//! The queries are fixed by this file alone: hand-picked points (borders, disputed areas, seas,
//! the antimeridian and the poles) under several worldviews, with and without `near`; uniform
//! points from a fixed integer generator (no floating-point maths makes them: each coordinate is
//! an integer count of 10⁻⁴ degrees divided by 10⁴, exact on every platform); and searches, find
//! and suggest.

#![forbid(unsafe_code)]

use placewise_pack::Container;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

use placewise::{FindOptions, LookupOptions, Session};

/// Format of the corpus lines; a change to it changes every hash.
pub const FORMAT: u32 = 1;

/// Uniform points by default.
pub const UNIFORM: usize = 20_000;

/// Seed of the uniform points.
pub const SEED: u64 = 20_261_215;

/// (what it tests, lat, lon).
pub const POINTS: &[(&str, f64, f64)] = &[
    ("Amsterdam", 52.3731, 4.8926),
    ("Toronto", 43.6532, -79.3832),
    ("Manhattan", 40.7831, -73.9712),
    ("Brooklyn", 40.6782, -73.9442),
    ("Bengaluru", 12.9716, 77.5946),
    ("Montreal", 45.5019, -73.5674),
    ("Tokyo", 35.6762, 139.6503),
    ("Sao Paulo", -23.5505, -46.6333),
    ("Lagos", 6.5244, 3.3792),
    ("Yosemite Valley", 37.7456, -119.5936),
    ("Banff", 51.1784, -115.5708),
    ("Srinagar, Kashmir", 34.0837, 74.7973),
    ("Gilgit, Kashmir", 35.9208, 74.3080),
    ("Aksai Chin", 35.2, 79.2),
    ("Shaksgam", 36.0, 76.5),
    ("Siachen", 35.42, 77.1),
    ("Arunachal, Tawang", 27.586, 91.859),
    ("Kalapani", 30.21, 80.98),
    ("Doklam", 27.29, 88.92),
    ("Shenzhen", 22.5431, 114.0579),
    ("Hong Kong", 22.3193, 114.1694),
    ("Macau", 22.1987, 113.5439),
    ("Zhuhai", 22.2707, 113.5767),
    ("Taipei", 25.0330, 121.5654),
    ("Kinmen", 24.4493, 118.3767),
    ("Spratly Islands", 10.0, 114.0),
    ("Senkaku", 25.75, 123.5),
    ("Dokdo", 37.2426, 131.8669),
    ("Kurils, Iturup", 45.0, 147.7),
    ("Sea of Japan", 40.0, 135.0),
    ("Crimea, Simferopol", 44.9521, 34.1024),
    ("Donetsk", 48.0159, 37.8029),
    ("Kosovo, Pristina", 42.6629, 21.1655),
    ("Cyprus Green Line", 35.1856, 33.3823),
    ("Transnistria", 46.8403, 29.6433),
    ("Abkhazia", 43.0015, 41.0234),
    ("Golan", 33.0, 35.75),
    ("West Bank", 31.9, 35.2),
    ("Western Sahara", 24.2155, -12.8858),
    ("Somaliland", 9.56, 44.065),
    ("Hala'ib", 22.2, 36.3),
    ("Bir Tawil", 21.87, 33.75),
    ("Abyei", 9.6, 28.4),
    ("Persian Gulf", 27.0, 51.5),
    ("Falklands", -51.7, -57.85),
    ("Essequibo", 6.5, -59.0),
    ("Point Roberts", 48.985, -123.07),
    ("Northwest Angle", 49.35, -95.05),
    ("Baarle", 51.44, 4.93),
    ("Fiji, antimeridian", -16.6, 179.99),
    ("Kiribati", 1.87, -157.4),
    ("North Pole", 90.0, 0.0),
    ("South Pole", -90.0, 0.0),
    ("Mid-Pacific", 0.0, -150.0),
    ("Mid-Atlantic", 30.0, -40.0),
    ("Gulf of Mexico", 25.0, -90.0),
    ("Lake Ontario", 43.6, -77.9),
    ("Salish Sea", 48.6, -123.1),
    ("Gulf of Maine", 43.0, -69.0),
    ("Lake Victoria", -1.0, 33.0),
    ("Null Island", 0.0, 0.0),
    ("Date line", 0.0, 180.0),
    ("Date line west", 0.0, -180.0),
];

/// Worldview orders the hand-picked points are asked under.
pub const WORLDVIEWS: &[&[&str]] = &[
    &["de_facto"],
    &["IN"],
    &["CN"],
    &["PK"],
    &["RU"],
    &["US"],
    &["disputed"],
    &["IN", "de_facto"],
];

/// Searched texts (find and suggest).
pub const TEXTS: &[&str] = &[
    "Toronto",
    "Paris",
    "Springfield",
    "London, Ontario",
    "New York",
    "Bangalore",
    "Bengaluru",
    "Mumbai",
    "Hong Kong",
    "Macau",
    "Taipei",
    "Kyiv",
    "Sea of Japan",
    "Lake Ontario",
    "Yosemite",
    "JFK",
    "LHR",
    "Ontario",
    "Kashmir",
    "Crimea",
    "Zürich",
    "São Paulo",
    "Москва",
    "東京",
    "Tor",
    "San Fr",
    "Los Ang",
    "Lake Vic",
    "48.8566, 2.3522",
    "Gulf of",
    "Baarle-Nassau",
    "Point Roberts",
    "Montréal",
    "Ottawa",
    "Delhi",
    "Washington",
    "Victoria",
    "Cambridge",
    "Portland",
    "Georgetown",
];

/// splitmix64: the uniform points' generator (integer arithmetic only).
struct SplitMix(u64);

impl SplitMix {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
}

/// `n` points uniform in latitude and longitude, to 10⁻⁴ degrees.
pub fn uniform(n: usize, seed: u64) -> Vec<(f64, f64)> {
    let mut g = SplitMix(seed);
    (0..n)
        .map(|_| {
            let lat = (g.next() % 1_800_001) as f64 / 10_000.0 - 90.0;
            let lon = (g.next() % 3_600_001) as f64 / 10_000.0 - 180.0;
            (lat, lon)
        })
        .collect()
}

/// One query of the corpus.
#[derive(Clone, Debug)]
pub enum Query {
    Lookup {
        set: &'static str,
        points: Vec<(f64, f64)>,
        worldview: Vec<String>,
        near: bool,
    },
    Find {
        text: &'static str,
        prefix: bool,
    },
}

/// The corpus's queries, in order.
pub fn queries(uniform_points: usize, seed: u64) -> Vec<Query> {
    let fixed: Vec<(f64, f64)> = POINTS.iter().map(|&(_, la, lo)| (la, lo)).collect();
    let mut out = Vec::new();
    for wv in WORLDVIEWS {
        for near in [true, false] {
            out.push(Query::Lookup {
                set: "fixed",
                points: fixed.clone(),
                worldview: wv.iter().map(|s| s.to_string()).collect(),
                near,
            });
        }
    }
    for chunk in uniform(uniform_points, seed).chunks(2000) {
        out.push(Query::Lookup {
            set: "uniform",
            points: chunk.to_vec(),
            worldview: vec!["de_facto".into()],
            near: true,
        });
    }
    for prefix in [false, true] {
        for &text in TEXTS {
            out.push(Query::Find { text, prefix });
        }
    }
    out
}

/// A lookup's line: the query and its answer, keys in a fixed order.
pub fn lookup_line(lat: f64, lon: f64, worldview: &[String], near: bool, answer: Value) -> String {
    let q = json!({"op": "lookup", "lat": lat, "lon": lon, "worldview": worldview, "near": near});
    serde_json::to_string(&json!({"q": q, "r": answer})).unwrap_or_default()
}

/// Answer the corpus, handing each line to `out`; returns (lines, sha256 hex). A query that
/// fails is answered `{"error": message}`, which is hashed like any answer.
pub fn run<C: Container>(
    session: &Session<C>,
    queries: &[Query],
    mut out: impl FnMut(&str),
) -> (usize, String) {
    let mut hash = Sha256::new();
    let mut lines = 0;
    let header = json!({"canon": FORMAT, "data_version": session.data_version()});
    let mut emit = |line: &str| {
        hash.update(line.as_bytes());
        hash.update(b"\n");
        out(line);
        lines += 1;
    };
    emit(&header.to_string());
    for q in queries {
        match q {
            Query::Lookup {
                points,
                worldview,
                near,
                ..
            } => {
                let lat: Vec<f64> = points.iter().map(|p| p.0).collect();
                let lon: Vec<f64> = points.iter().map(|p| p.1).collect();
                let opt = LookupOptions {
                    worldview: worldview.clone(),
                    near: *near,
                    ..LookupOptions::default()
                };
                match session.lookup(&lat, &lon, &opt) {
                    Ok(found) => {
                        for (i, r) in found.into_iter().enumerate() {
                            emit(&lookup_line(lat[i], lon[i], worldview, *near, r));
                        }
                    }
                    Err(e) => {
                        for i in 0..lat.len() {
                            emit(&lookup_line(
                                lat[i],
                                lon[i],
                                worldview,
                                *near,
                                json!({"error": e.to_string()}),
                            ));
                        }
                    }
                }
            }
            Query::Find { text, prefix } => {
                let opt = FindOptions {
                    prefix: *prefix,
                    ..FindOptions::default()
                };
                let r = session
                    .find(text, &opt)
                    .unwrap_or_else(|e| json!({"error": e.to_string()}));
                let q = json!({"op": if *prefix { "suggest" } else { "find" }, "text": text});
                emit(&serde_json::to_string(&json!({"q": q, "r": r})).unwrap_or_default());
            }
        }
    }
    let digest = hash.finalize();
    let hex: String = digest.iter().map(|b| format!("{b:02x}")).collect();
    (lines, hex)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn uniform_points_are_fixed() {
        let p = uniform(3, SEED);
        assert_eq!(p.len(), 3);
        assert!(p.iter().all(|&(la, lo)| la.abs() <= 90.0 && lo.abs() <= 180.0));
        assert_eq!(p, uniform(3, SEED));
        // the generator's first output, so a change to it is seen
        assert_eq!(SplitMix(0).next(), 0xE220_A839_7B1D_CDAF);
    }
}
