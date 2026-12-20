//! The manifests: `pack.json`, each `layer.json` and each polygon layer's `grid/meta.json`
//! (docs/pack-format.md).

use serde_json::Value;

use crate::error::Error;

/// A layer's geometry kind.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Kind {
    Point,
    Polygon,
    /// A kind this reader doesn't know (later schemas' `line`): its columns still read.
    Other(String),
}

/// A field's stored type.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FieldType {
    /// Strings, stored as indexes into the layer's string table.
    Str,
    /// A numeric type (`i1` ... `f8`, `bool`).
    Number(crate::Dtype),
}

/// How a layer's ids are derived from its other fields (docs/pack-format-schema2.md, "Derived ids").
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct IdTemplateSpec {
    pub template: String,
    pub repeat: String,
    pub exceptions: u64,
}

/// One field of a layer.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FieldMeta {
    pub name: String,
    pub ty: FieldType,
    /// The null sentinel of an integer field.
    pub null: Option<i64>,
    /// Set on `id` when the layer derives its ids.
    pub template: Option<IdTemplateSpec>,
}

/// A layer's `layer.json`.
#[derive(Debug, Clone, PartialEq)]
pub struct LayerMeta {
    pub name: String,
    pub kind: Kind,
    pub count: u64,
    pub sources: Vec<String>,
    /// In `layer.json` order.
    pub fields: Vec<FieldMeta>,
    pub raw: Value,
}

impl LayerMeta {
    /// Parse a `layer.json` document.
    pub fn parse(value: Value) -> Result<Self, Error> {
        let bad = |why: &str| Error::Format(format!("layer.json: {why}"));
        let name = value
            .get("name")
            .and_then(Value::as_str)
            .ok_or_else(|| bad("no name"))?
            .to_string();
        let kind = match value.get("kind").and_then(Value::as_str) {
            Some("point") => Kind::Point,
            Some("polygon") => Kind::Polygon,
            Some(other) => Kind::Other(other.to_string()),
            None => return Err(bad("no kind")),
        };
        let count = value
            .get("count")
            .and_then(Value::as_u64)
            .ok_or_else(|| bad("no count"))?;
        let fields = value
            .get("fields")
            .and_then(Value::as_object)
            .ok_or_else(|| bad("no fields"))?
            .iter()
            .map(|(name, spec)| field(name, spec))
            .collect::<Result<_, _>>()?;
        Ok(Self {
            name,
            kind,
            count,
            sources: strings(value.get("sources")),
            fields,
            raw: value,
        })
    }

    /// The field called `name`.
    pub fn field(&self, name: &str) -> Option<&FieldMeta> {
        self.fields.iter().find(|f| f.name == name)
    }
}

fn field(name: &str, spec: &Value) -> Result<FieldMeta, Error> {
    let ty = spec.get("type").and_then(Value::as_str).unwrap_or("");
    let ty = match ty {
        "str" => FieldType::Str,
        other => FieldType::Number(crate::Dtype::from_field_type(other).ok_or_else(|| {
            Error::Format(format!("layer.json: field {name:?} has unknown type {other:?}"))
        })?),
    };
    let template = spec
        .get("template")
        .and_then(Value::as_str)
        .map(|t| IdTemplateSpec {
            template: t.to_string(),
            repeat: spec
                .get("repeat")
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_string(),
            exceptions: spec.get("exceptions").and_then(Value::as_u64).unwrap_or(0),
        });
    Ok(FieldMeta {
        name: name.to_string(),
        ty,
        null: spec.get("null").and_then(Value::as_i64),
        template,
    })
}

fn strings(value: Option<&Value>) -> Vec<String> {
    value
        .and_then(Value::as_array)
        .map(|a| a.iter().filter_map(|v| v.as_str().map(String::from)).collect())
        .unwrap_or_default()
}

/// A pack's `pack.json`.
#[derive(Debug, Clone, PartialEq)]
pub struct PackManifest {
    pub schema: u32,
    pub name: String,
    pub version: String,
    pub created: Option<String>,
    pub layers: Vec<String>,
    pub sources: Vec<String>,
    pub raw: Value,
}

impl PackManifest {
    /// Parse a `pack.json` document.
    pub fn parse(value: Value) -> Result<Self, Error> {
        let text = |key: &str| {
            value
                .get(key)
                .and_then(Value::as_str)
                .map(String::from)
                .ok_or_else(|| Error::Format(format!("pack.json: missing {key:?}")))
        };
        if value.get("layers").and_then(Value::as_array).is_none() {
            return Err(Error::Format("pack.json: missing \"layers\"".into()));
        }
        Ok(Self {
            schema: value.get("schema").and_then(Value::as_u64).unwrap_or(0) as u32,
            name: text("name")?,
            version: text("version")?,
            created: value.get("created").and_then(Value::as_str).map(String::from),
            layers: strings(value.get("layers")),
            sources: strings(value.get("sources")),
            raw: value,
        })
    }
}

/// A polygon layer's grid (`grid/meta.json`): the rectangle of world cells stored.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct GridMeta {
    pub cell_deg: f64,
    pub rows: u64,
    pub cols: u64,
    pub row0: u64,
    pub col0: u64,
}

impl GridMeta {
    /// Parse a `grid/meta.json` document; schema-1 grids have no `row0` / `col0` (0).
    pub fn parse(value: &Value) -> Result<Self, Error> {
        let num = |key: &str| value.get(key).and_then(Value::as_u64);
        let cell_deg = value
            .get("cell_deg")
            .and_then(Value::as_f64)
            .filter(|c| *c > 0.0 && c.is_finite())
            .ok_or_else(|| Error::Format("grid/meta.json: no cell_deg".into()))?;
        Ok(Self {
            cell_deg,
            rows: num("rows").ok_or_else(|| Error::Format("grid/meta.json: no rows".into()))?,
            cols: num("cols").ok_or_else(|| Error::Format("grid/meta.json: no cols".into()))?,
            row0: num("row0").unwrap_or(0),
            col0: num("col0").unwrap_or(0),
        })
    }
}
