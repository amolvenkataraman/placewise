//! JSON whose objects keep the document's order.
//!
//! `serde_json`'s maps are sorted by key unless the whole build turns its `preserve_order` feature
//! on, which a library must neither do nor rely on: Cargo unifies features, so it would change the
//! maps of every other crate of the application. What depends on the order something was written in
//! (a manifest's layers, an overrides document's tables) is read through [`Ordered`] instead.

use core::fmt;

use serde::de::{Deserialize, Deserializer, Error as _, MapAccess, SeqAccess, Visitor};
use serde_json::Value;

/// A JSON value with its objects in document order.
#[derive(Debug, Clone, PartialEq)]
pub enum Ordered {
    /// Keys and values as written; a key written twice is here twice.
    Object(Vec<(String, Ordered)>),
    Array(Vec<Ordered>),
    /// Null, a boolean, a number or a string.
    Scalar(Value),
}

impl Ordered {
    /// Parse a JSON document.
    pub fn parse(json: &[u8]) -> Result<Self, serde_json::Error> {
        serde_json::from_slice(json)
    }

    /// An object's members, in order; `None` for another value.
    pub fn as_object(&self) -> Option<&[(String, Ordered)]> {
        match self {
            Self::Object(members) => Some(members),
            _ => None,
        }
    }

    /// An object's member `key` (the last, when it is written twice, as `serde_json` reads it).
    pub fn get(&self, key: &str) -> Option<&Ordered> {
        let members = self.as_object()?;
        members.iter().rev().find(|(k, _)| k == key).map(|(_, v)| v)
    }

    /// A string's text.
    pub fn as_str(&self) -> Option<&str> {
        match self {
            Self::Scalar(v) => v.as_str(),
            _ => None,
        }
    }

    /// The same value as `serde_json` holds it.
    pub fn to_value(&self) -> Value {
        match self {
            Self::Object(m) => Value::Object(m.iter().map(|(k, v)| (k.clone(), v.to_value())).collect()),
            Self::Array(a) => Value::Array(a.iter().map(Self::to_value).collect()),
            Self::Scalar(v) => v.clone(),
        }
    }
}

impl<'de> Deserialize<'de> for Ordered {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        struct AnyValue;

        impl<'de> Visitor<'de> for AnyValue {
            type Value = Ordered;

            fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                f.write_str("a JSON value")
            }

            fn visit_unit<E>(self) -> Result<Ordered, E> {
                Ok(Ordered::Scalar(Value::Null))
            }

            fn visit_bool<E>(self, v: bool) -> Result<Ordered, E> {
                Ok(Ordered::Scalar(v.into()))
            }

            fn visit_i64<E>(self, v: i64) -> Result<Ordered, E> {
                Ok(Ordered::Scalar(v.into()))
            }

            fn visit_u64<E>(self, v: u64) -> Result<Ordered, E> {
                Ok(Ordered::Scalar(v.into()))
            }

            fn visit_f64<E: serde::de::Error>(self, v: f64) -> Result<Ordered, E> {
                let n = serde_json::Number::from_f64(v).ok_or_else(|| E::custom("not a finite number"))?;
                Ok(Ordered::Scalar(Value::Number(n)))
            }

            fn visit_str<E>(self, v: &str) -> Result<Ordered, E> {
                Ok(Ordered::Scalar(v.into()))
            }

            fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<Ordered, A::Error> {
                let mut out = Vec::new();
                while let Some(v) = seq.next_element()? {
                    out.push(v);
                }
                Ok(Ordered::Array(out))
            }

            fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Ordered, A::Error> {
                let mut out = Vec::new();
                while let Some(kv) = map.next_entry()? {
                    out.push(kv);
                }
                Ok(Ordered::Object(out))
            }
        }

        deserializer.deserialize_any(AnyValue).map_err(D::Error::custom)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const DOC: &str = r#"{"z": [1, -2, 2.5, "t", null, true], "a": {"y": 1, "b": {}}, "m": 3}"#;

    #[test]
    fn objects_keep_the_documents_order() {
        let doc = Ordered::parse(DOC.as_bytes()).unwrap();
        let keys = |o: &Ordered| -> Vec<String> {
            let members = o.as_object().unwrap();
            members.iter().map(|(k, _)| k.clone()).collect()
        };
        assert_eq!(keys(&doc), ["z", "a", "m"]);
        assert_eq!(keys(doc.get("a").unwrap()), ["y", "b"]);
        assert_eq!(doc.get("z").unwrap().as_object(), None);
    }

    #[test]
    fn it_is_the_value_serde_json_reads() {
        for text in [DOC, "[]", "null", "\"é\"", r#"{"a": 1, "a": 2}"#] {
            let want: Value = serde_json::from_str(text).unwrap();
            assert_eq!(Ordered::parse(text.as_bytes()).unwrap().to_value(), want);
        }
        assert_eq!(
            Ordered::parse(br#"{"a": 1, "a": 2}"#).unwrap().get("a"),
            Some(&Ordered::Scalar(2.into()))
        );
        assert!(Ordered::parse(b"{\"a\": ").is_err());
    }
}
