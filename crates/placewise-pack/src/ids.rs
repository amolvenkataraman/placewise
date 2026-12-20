//! Derived ids (docs/pack-format-schema2.md, "Derived ids"): a layer's `id` built from its other string
//! fields by a template, `postal:{country}:{name:compact}`, numbered by `repeat` (`:{n}`) from
//! the second row holding the same values.

use std::collections::HashMap;

use crate::error::Error;

const NUMBER: &str = "{n}";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Transform {
    None,
    /// Spaces and hyphens dropped.
    Compact,
    /// The text after the last `:` (all of it when there is none).
    Tail,
}

impl Transform {
    fn apply<'s>(self, s: &'s str, buf: &'s mut String) -> &'s str {
        match self {
            Self::None => s,
            Self::Compact => {
                buf.clear();
                buf.extend(s.chars().filter(|c| *c != ' ' && *c != '-'));
                buf
            }
            Self::Tail => s.rsplit_once(':').map_or(s, |(_, t)| t),
        }
    }
}

/// A parsed id template.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Template {
    head: String,
    /// (field, transform, the literal after it)
    steps: Vec<(String, Transform, String)>,
    repeat: String,
}

impl Template {
    /// Parse `text` and `repeat` ("" for none) as layer.json gives them.
    pub fn parse(text: &str, repeat: &str) -> Result<Self, Error> {
        let bad = |why: &str| Error::Format(format!("id template {text:?}: {why}"));
        let mut literals = vec![String::new()];
        let mut steps = Vec::new();
        let mut rest = text;
        while let Some(open) = rest.find('{') {
            let close = rest[open..].find('}').ok_or_else(|| bad("unbalanced braces"))? + open;
            literals.last_mut().expect("one").push_str(&rest[..open]);
            let inner = &rest[open + 1..close];
            let (field, transform) = inner.split_once(':').unwrap_or((inner, ""));
            let ident = |s: &str| {
                let mut c = s.chars();
                c.next().is_some_and(|f| f.is_ascii_alphabetic() || f == '_')
                    && c.all(|ch| ch.is_ascii_alphanumeric() || ch == '_')
            };
            if !ident(field) {
                return Err(bad("malformed placeholder"));
            }
            let transform = match transform {
                "" if !inner.contains(':') => Transform::None,
                "compact" => Transform::Compact,
                "tail" => Transform::Tail,
                other => return Err(bad(&format!("unknown transform {other:?}"))),
            };
            steps.push((field.to_string(), transform));
            literals.push(String::new());
            rest = &rest[close + 1..];
        }
        literals.last_mut().expect("one").push_str(rest);
        if literals.iter().any(|l| l.contains('}')) {
            return Err(bad("unbalanced braces"));
        }
        let others = repeat.replacen(NUMBER, "", 1);
        if !repeat.is_empty() && (!repeat.contains(NUMBER) || others.contains(['{', '}'])) {
            return Err(bad("repeat must hold {n} once"));
        }
        let head = literals.remove(0);
        Ok(Self {
            head,
            steps: steps
                .into_iter()
                .zip(literals)
                .map(|((f, t), lit)| (f, t, lit))
                .collect(),
            repeat: repeat.to_string(),
        })
    }

    /// The fields the placeholders name, in template order.
    pub fn fields(&self) -> impl Iterator<Item = &str> {
        self.steps.iter().map(|(f, _, _)| f.as_str())
    }

    /// Whether rows holding the same values are numbered.
    pub fn repeats(&self) -> bool {
        !self.repeat.is_empty()
    }

    /// The id of a row whose placeholder fields hold `values` (template order) and that is the
    /// `n`-th row holding them.
    pub fn render(&self, values: &[&str], n: u32) -> String {
        let mut out = self.head.clone();
        let mut buf = String::new();
        for ((_, transform, literal), value) in self.steps.iter().zip(values) {
            out.push_str(transform.apply(value, &mut buf));
            out.push_str(literal);
        }
        if n > 1 && self.repeats() {
            out.push_str(&self.repeat.replacen(NUMBER, &n.to_string(), 1));
        }
        out
    }
}

/// For each row, 1 + how many earlier rows hold the same codes in every one of `columns`.
pub fn occurrences(columns: &[&[i32]], count: usize) -> Vec<u32> {
    let mut seen: HashMap<Vec<i32>, u32> = HashMap::new();
    (0..count)
        .map(|row| {
            let key: Vec<i32> = columns.iter().map(|c| c[row]).collect();
            let n = seen.entry(key).or_insert(0);
            *n += 1;
            *n
        })
        .collect()
}

/// A feature's stable id (docs/pack-format.md, "Stable feature ids"): the first 8 bytes,
/// big-endian, of the SHA-256 of its UTF-8 `id`.
pub fn fid(id: &str) -> u64 {
    use sha2::{Digest, Sha256};
    let digest = Sha256::digest(id.as_bytes());
    let mut first = [0u8; 8];
    first.copy_from_slice(&digest[..8]);
    u64::from_be_bytes(first)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn renders_like_the_writer() {
        let t = Template::parse("postal:{country}:{name:compact}", ":{n}").unwrap();
        assert_eq!(t.fields().collect::<Vec<_>>(), ["country", "name"]);
        assert_eq!(t.render(&["CA", "K1A 0B1"], 1), "postal:CA:K1A0B1");
        assert_eq!(t.render(&["US", "100-01"], 3), "postal:US:10001:3");
        let t = Template::parse("wikidata:{id:tail}", "").unwrap();
        assert_eq!(t.render(&["geonames:123"], 2), "wikidata:123");
        assert_eq!(t.render(&["123"], 1), "wikidata:123");
        let t = Template::parse("row", "#{n}").unwrap();
        assert_eq!(
            (t.render(&[], 1), t.render(&[], 2)),
            ("row".into(), "row#2".into())
        );
    }

    #[test]
    fn refuses_malformed_templates() {
        for (text, repeat) in [
            ("a{b", ""),
            ("a}b", ""),
            ("{1x}", ""),
            ("{a:upper}", ""),
            ("{a}", "x"),
            ("{a}", "{n}{n}"),
        ] {
            assert!(Template::parse(text, repeat).is_err(), "{text} {repeat}");
        }
    }

    #[test]
    fn counts_rows_holding_the_same_values() {
        let a = [1, 1, 2, 1, 2];
        let b = [5, 6, 5, 5, 5];
        assert_eq!(occurrences(&[&a, &b], 5), [1, 1, 1, 2, 2]);
        assert_eq!(occurrences(&[], 3), [1, 2, 3]);
    }

    #[test]
    fn fid_is_the_first_eight_bytes_of_the_sha256() {
        // sha256("")[..8], as packbuild.worldviews.tables.fid computes it
        assert_eq!(fid(""), 0xe3b0_c442_98fc_1c14);
    }
}
