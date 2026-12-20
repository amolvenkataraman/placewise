//! Resolution, one case per shape of the language policy (docs/naming.md, "Policy cases").

use super::*;

/// The language policy's lists these cases read (placewise-data datasets/languages).
fn policy() -> BTreeMap<String, Vec<String>> {
    [
        ("CN", &["zh-Hans"][..]),
        ("HK", &["zh-Hant-HK", "en"]),
        ("MO", &["zh-Hant-MO", "pt"]),
        ("TW", &["zh-Hant-TW"]),
        ("BE", &["nl", "fr"]),
        ("BE-BRU", &["fr", "nl"]),
        ("CH", &["de", "fr", "it", "rm"]),
        ("CH-GR", &["de", "rm", "it"]),
        ("CA", &["en", "fr"]),
        ("CA-QC", &["fr"]),
        ("IN", &["hi", "en"]),
        ("IN-TN", &["ta", "en"]),
        ("JP", &["ja"]),
        ("KR", &["ko"]),
        ("RU", &["ru"]),
        ("SA", &["ar"]),
    ]
    .into_iter()
    .map(|(k, v)| (k.to_string(), v.iter().map(|s| s.to_string()).collect()))
    .collect()
}

/// Candidates from (tag, text, kind) in table order, one table.
fn cands(rows: &[(&'static str, &'static str, &'static str)]) -> Vec<Cand<'static>> {
    let mut out = Vec::new();
    mark(
        rows.iter().map(|&(tag, text, kind)| NameEntry {
            text,
            tag,
            kind,
            source: "test",
        }),
        &mut out,
    );
    out
}

fn prefs(langs: &[&str]) -> Prefs {
    Prefs::parse(&langs.iter().map(|s| s.to_string()).collect::<Vec<_>>(), &[]).unwrap()
}

fn name<'a>(c: &'a [Cand<'a>], region: &str, p: &Prefs) -> &'a str {
    resolve(c, region, &policy(), p).map_or("<stored>", |i| c[i].entry.text)
}

#[test]
fn policy_cases_by_default_and_in_english() {
    let local = Prefs::default();
    let en = prefs(&["en"]);
    let cases: &[(&str, &[(&'static str, &'static str, &'static str)], &str, &str)] = &[
        (
            "CN",
            &[("en", "Beijing", "local"), ("zh-Hans", "北京市", "local")],
            "北京市",
            "Beijing",
        ),
        (
            "HK",
            &[("en", "Hong Kong", "local"), ("zh-Hant-HK", "香港", "local")],
            "香港",
            "Hong Kong",
        ),
        (
            "MO",
            &[
                ("en", "Macao", "local"),
                ("pt", "Macau", "official"),
                ("zh-Hant", "澳門", "local"),
            ],
            "澳門",
            "Macao",
        ),
        (
            "TW",
            &[("en", "Taipei", "local"), ("zh-Hant-TW", "臺北市", "official")],
            "臺北市",
            "Taipei",
        ),
        (
            "BE-BRU",
            &[
                ("en", "Brussels", "local"),
                ("fr", "Bruxelles", "local"),
                ("nl", "Brussel", "local"),
            ],
            "Bruxelles",
            "Brussels",
        ),
        (
            "BE-VAN",
            &[("en", "Antwerp", "local"), ("nl", "Antwerpen", "local")],
            "Antwerpen",
            "Antwerp",
        ),
        (
            "CH-GR",
            &[
                ("de", "Chur", "local"),
                ("it", "Coira", "local"),
                ("rm", "Cuira", "local"),
            ],
            "Chur",
            "Chur",
        ),
        (
            "CA-QC",
            &[("en", "Montreal", "local"), ("fr", "Montréal", "official")],
            "Montréal",
            "Montreal",
        ),
        (
            "IN-TN",
            &[("en", "Chennai", "local"), ("ta", "சென்னை", "local")],
            "சென்னை",
            "Chennai",
        ),
        (
            "JP",
            &[("en", "Tokyo", "local"), ("ja", "東京", "local")],
            "東京",
            "Tokyo",
        ),
        (
            "KR",
            &[("en", "Seoul", "local"), ("ko", "서울", "local")],
            "서울",
            "Seoul",
        ),
        (
            "RU",
            &[("en", "Moscow", "local"), ("ru", "Москва", "local")],
            "Москва",
            "Moscow",
        ),
        (
            "SA",
            &[("ar", "الرياض", "local"), ("en", "Riyadh", "local")],
            "الرياض",
            "Riyadh",
        ),
    ];
    for (region, rows, want_local, want_en) in cases {
        let c = cands(rows);
        assert_eq!(name(&c, region, &local), *want_local, "{region} default");
        assert_eq!(name(&c, region, &en), *want_en, "{region} en");
        // CH-GR has no English name: the English request falls back to the local languages
    }
}

#[test]
fn operator_overrides_come_before_the_policy() {
    let c = cands(&[("en", "Chennai", "local"), ("ta", "சென்னை", "local")]);
    let mut p = Prefs::default();
    p.regions
        .insert("IN-TN".into(), vec![Token::Tag("en".into()), Token::Local]);
    assert_eq!(name(&c, "IN-TN", &p), "Chennai");
    // a country-wide override applies to its subdivisions
    let mut p = Prefs::default();
    p.regions.insert("IN".into(), vec![Token::Tag("en".into())]);
    assert_eq!(name(&c, "IN-TN", &p), "Chennai");
    // `local` in an override is the policy's list
    assert_eq!(
        local_languages(
            "IN-TN",
            &policy(),
            &Prefs::parse(&[], &[("in-tn".into(), vec!["local".into(), "en".into()])]).unwrap()
        ),
        ["ta", "en"]
    );
}

#[test]
fn local_anywhere_in_the_list_and_the_implicit_tail() {
    let c = cands(&[
        ("en", "Brussels", "local"),
        ("fr", "Bruxelles", "local"),
        ("nl", "Brussel", "local"),
    ]);
    // de is missing: local next
    assert_eq!(name(&c, "BE-BRU", &prefs(&["de", "local", "en"])), "Bruxelles");
    // a list without local still ends with the local languages
    assert_eq!(name(&c, "BE-BRU", &prefs(&["de"])), "Bruxelles");
    assert_eq!(
        wanted("BE-BRU", &policy(), &prefs(&["nl", "local"])),
        ["nl", "fr"]
    );
    // nothing at all: the stored name
    let none = cands(&[("und", "Bruxelles-Capitale", "local")]);
    assert_eq!(name(&none, "BE-BRU", &prefs(&["en"])), "<stored>");
    // no region: only the list
    assert_eq!(name(&c, "", &Prefs::default()), "<stored>");
}

#[test]
fn tag_matching_levels() {
    assert_eq!(match_level("zh-Hant-HK", "zh-Hant-HK"), Some(0));
    assert_eq!(match_level("zh", "zh-Hans"), Some(1));
    assert_eq!(match_level("pt", "pt-MO"), Some(1));
    assert_eq!(match_level("zh-Hant-HK", "zh-Hant"), Some(2));
    assert_eq!(match_level("zh-Hant", "zh-Hans"), None);
    assert_eq!(match_level("en", "eng"), None);
    assert_eq!(match_level("und", "und"), None);
    // an exact tag beats an earlier, looser one
    let c = cands(&[
        ("zh-Hant", "香港特別行政區", "local"),
        ("zh-Hant-HK", "香港", "local"),
    ]);
    assert_eq!(c[best(&c, "zh-Hant-HK").unwrap()].entry.text, "香港");
    // a more specific one beats a less specific one
    let c = cands(&[
        ("zh", "香港", "local"),
        ("zh-Hans", "香港", "local"),
        ("zh-Hans-HK", "香港特区", "local"),
    ]);
    assert_eq!(c[best(&c, "zh-Hans").unwrap()].entry.tag, "zh-Hans");
}

#[test]
fn display_names_and_english() {
    // a group led by an alias has no display name; only en/en-* is English
    let c = cands(&[
        ("de", "Peking", "alias"),
        ("de", "Beijing", "local"),
        ("en-GB", "Peking", "local"),
        ("fr", "Pékin", "local"),
        ("fr", "Beijing", "alias"),
    ]);
    assert!(!c[0].display && !c[1].display && c[2].display && c[3].display && !c[4].display);
    assert_eq!(c[english(&c).unwrap()].entry.text, "Peking");
    let latin = cands(&[("fr", "Paris", "local")]);
    assert_eq!(english(&latin), None);
    assert_eq!(name(&c, "", &prefs(&["de"])), "<stored>");
}

#[test]
fn tokens() {
    assert_eq!(Token::parse("LOCAL").unwrap(), Token::Local);
    assert_eq!(
        Token::parse("zh_hant_hk").unwrap(),
        Token::Tag("zh-Hant-HK".into())
    );
    assert_eq!(Token::parse("sr-latn").unwrap(), Token::Tag("sr-Latn".into()));
    assert_eq!(
        Token::parse("zh-Latn-pinyin").unwrap(),
        Token::Tag("zh-Latn-pinyin".into())
    );
    assert!(Token::parse("").is_err());
    assert!(Token::parse("en--US").is_err());
    assert!(Token::parse("e1").is_err());
    assert_eq!(Prefs::parse(&[], &[]).unwrap(), Prefs::default());
}

#[test]
fn a_worldview_name_replaces_its_tag_and_regions_not_other_scripts() {
    use crate::names::replaces;
    assert!(replaces("zh-Hant", "zh-Hant"));
    assert!(replaces("zh-Hant", "zh-Hant-TW"));
    assert!(replaces("en", "en-CA"));
    assert!(!replaces("sr", "sr-Latn"));
    assert!(!replaces("zh-Hant", "zh-Hans"));
    assert!(!replaces("zh-Hant-TW", "zh-Hant"));
}

#[test]
fn an_english_transliteration_answers_english_after_the_list_before_local() {
    // Sansha (CN): no English display name; GeoNames' romanisation as the English fallback
    let c = cands(&[
        ("en", "Sansha", "transliteration"),
        ("und", "Sansha", "local"),
        ("zh-Hans", "三沙市", "local"),
    ]);
    assert!(!c[0].display);
    assert_eq!(english(&c), None, "never name_en");
    assert_eq!(name(&c, "CN", &prefs(&["en"])), "Sansha");
    assert_eq!(name(&c, "CN", &prefs(&["en-GB"])), "Sansha");
    assert_eq!(name(&c, "CN", &prefs(&["local"])), "三沙市");
    // a listed language with a display name comes first
    assert_eq!(name(&c, "CN", &prefs(&["en", "zh-Hans"])), "三沙市");
    assert_eq!(name(&c, "CN", &prefs(&["en", "local"])), "三沙市");
    // another language does not take it
    assert_eq!(name(&c, "CN", &prefs(&["fr"])), "三沙市");
    // a real English name wins
    let real = cands(&[("en", "Sansha City", "local"), ("zh-Hans", "三沙市", "local")]);
    assert_eq!(name(&real, "CN", &prefs(&["en"])), "Sansha City");
}

#[test]
fn a_chinese_reader_gets_the_other_script_before_a_third_language() {
    let delhi = cands(&[
        ("en", "Delhi", "local"),
        ("hi", "दिल्ली", "local"),
        ("zh-Hans", "德里", "local"),
    ]);
    assert_eq!(name(&delhi, "IN", &prefs(&["zh-Hant"])), "德里");
    assert_eq!(name(&delhi, "IN", &prefs(&["zh-Hant-TW"])), "德里");
    // the list comes first, and another language takes neither
    assert_eq!(name(&delhi, "IN", &prefs(&["zh-Hant", "en"])), "Delhi");
    assert_eq!(name(&delhi, "IN", &prefs(&["ja"])), "दिल्ली");
    // both scripts there: the one asked for
    let tokyo = cands(&[
        ("ja", "東京都", "local"),
        ("zh-Hans", "东京都", "local"),
        ("zh-Hant", "東京都 (繁)", "local"),
    ]);
    assert_eq!(name(&tokyo, "JP", &prefs(&["zh-Hant"])), "東京都 (繁)");
    assert_eq!(name(&tokyo, "JP", &prefs(&["zh-Hans"])), "东京都");
    // `local` keeps the policy's script: no other script's name stands in for it
    let taiwan = cands(&[("zh-Hans", "台湾", "local")]);
    assert_eq!(name(&taiwan, "TW", &Prefs::default()), "<stored>");
}

#[test]
fn a_views_name_in_other_languages_answers_only_the_languages_listed() {
    // Zangnan under CN (0012): its English and Chinese names, nothing else
    let zangnan = [("en", "Zangnan"), ("zh-Hans", "藏南")];
    let p = policy();
    let pick = |region: &str, langs: &[&str]| over_pick(&zangnan, region, &p, &prefs(langs));
    assert_eq!(pick("", &["zh-Hans"]), Some("藏南"));
    assert_eq!(pick("", &["zh"]), Some("藏南")); // a more specific tag answers
    assert_eq!(pick("", &["zh-Hans-CN"]), Some("藏南")); // a region of it too
    assert_eq!(pick("", &["en"]), Some("Zangnan"));
    // `local` is the region's languages: zh-Hans in China, none at sea
    assert_eq!(pick("CN", &[]), Some("藏南"));
    assert_eq!(pick("", &[]), None);
    // a language the view has no name in gets None (the caller keeps the English view name),
    // not a fallback to local: Korean in China is not Chinese
    assert_eq!(pick("CN", &["ko"]), None);
    assert_eq!(pick("CN", &["ko", "zh-Hans"]), Some("藏南"));
    // the list's order decides
    assert_eq!(pick("", &["en", "zh-Hans"]), Some("Zangnan"));
    // a script is not a region: zh-Hant does not take the zh-Hans name
    assert_eq!(pick("", &["zh-Hant"]), None);
    // East Sea under KO (0033): Korean in Korean, else nothing
    let east_sea = [("en", "East Sea"), ("ko", "동해")];
    assert_eq!(over_pick(&east_sea, "", &p, &prefs(&["ko"])), Some("동해"));
    assert_eq!(over_pick(&east_sea, "", &p, &prefs(&["ja"])), None);
}

#[test]
fn every_part_is_named_in_the_points_languages() {
    // the maintainer's decision (docs/naming.md, "A point's languages"): a point in Karnataka
    // names India in Kannada, not in Hindi (India's own first language)
    let mut pol = policy();
    pol.insert("IN-KA".into(), vec!["kn".into(), "en".into()]);
    let india = cands(&[
        ("en", "India", "local"),
        ("hi", "भारत", "local"),
        ("kn", "ಭಾರತ", "local"),
    ]);
    let local = Prefs::default();
    let at = |region: &'static str| Some((region, &pol));
    let pick = |c: &[Cand<'_>], point: Option<Point<'_>>, p: &Prefs| {
        resolve_at(c, point, "IN", &pol, p).map(|i| c[i].entry.text.to_string())
    };
    assert_eq!(pick(&india, None, &local).as_deref(), Some("भारत"));
    assert_eq!(pick(&india, at("IN-KA"), &local).as_deref(), Some("ಭಾರತ"));
    assert_eq!(pick(&india, at("IN"), &local).as_deref(), Some("भारत"));
    assert_eq!(
        pick(&india, at("IN-KA"), &prefs(&["en"])).as_deref(),
        Some("India")
    );
    // no name in the point's languages: the point's English (its list goes on to `en`) ...
    let no_kn = cands(&[("en", "India", "local"), ("hi", "भारत", "local")]);
    assert_eq!(pick(&no_kn, at("IN-KA"), &local).as_deref(), Some("India"));
    // ... and without that, the part's own order as before
    let hi_only = cands(&[("hi", "भारत", "local")]);
    assert_eq!(pick(&hi_only, at("IN-KA"), &local).as_deref(), Some("भारत"));
    // an empty region (no table of its own) leaves the part's order alone
    assert_eq!(pick(&india, at(""), &local).as_deref(), Some("भारत"));
}
