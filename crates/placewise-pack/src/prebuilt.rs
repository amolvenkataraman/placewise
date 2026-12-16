//! Prebuilt indexes (docs/pack-format.md, "Prebuilt indexes"): the trees a reader would otherwise
//! build at runtime, computed here by the reader's own code so a pack can store them, and so a
//! reader that uses them answers exactly as one that builds them.
//!
//! - a point layer's k-d tree ([`crate::PointIndex`]): `<layer>/kd/order` (u4, n), `<layer>/kd/box`
//!   (f4, m x 6) and `<layer>/kd/node` (u4, m x 4);
//! - a polygon layer's tree over its features' border caps ([`crate::PolygonLayer`]'s distances):
//!   `<layer>/edges/cap` (f8, m x 4), `<layer>/edges/node` (u4, m x 3) and `<layer>/edges/kids`
//!   (u4).

use crate::array::Dtype;
use crate::container::Container;
use crate::edges::{CAP, META};
use crate::error::Error;
use crate::manifest::Kind;
use crate::pack::Pack;
use crate::points::{BOX, LINK, PointIndex};

/// One section to store: its name, dtype, shape and little-endian bytes.
#[derive(Debug, Clone, PartialEq)]
pub struct Section {
    pub name: String,
    pub dtype: Dtype,
    pub shape: Vec<u64>,
    pub data: Vec<u8>,
}

/// Every name a prebuilt index section of `layer` may have.
pub fn section_names(layer: &str) -> [String; 6] {
    [
        "kd/order",
        "kd/box",
        "kd/node",
        "edges/cap",
        "edges/node",
        "edges/kids",
    ]
    .map(|r| format!("{layer}/{r}"))
}

/// Whether section `name` is a prebuilt index section (`<layer>/kd/*`, `<layer>/edges/*`).
pub fn is_prebuilt(name: &str) -> bool {
    name.split_once('/').is_some_and(|(_, rest)| {
        matches!(
            rest,
            "kd/order" | "kd/box" | "kd/node" | "edges/cap" | "edges/node" | "edges/kids"
        )
    })
}

fn bytes_u32(v: &[u32]) -> Vec<u8> {
    v.iter().flat_map(|x| x.to_le_bytes()).collect()
}

fn bytes_f64(v: &[f64]) -> Vec<u8> {
    v.iter().flat_map(|x| x.to_le_bytes()).collect()
}

/// The prebuilt index sections of every layer of `pack`, built from its points and vertices
/// (never read from sections it may hold already). Empty layers get none.
pub fn sections<C: Container>(pack: &Pack<C>) -> Result<Vec<Section>, Error> {
    let mut out = Vec::new();
    for meta in pack.layers() {
        let name = &meta.name;
        let section = |rel: &str, dtype: Dtype, shape: Vec<u64>, data: Vec<u8>| Section {
            name: format!("{name}/{rel}"),
            dtype,
            shape,
            data,
        };
        match meta.kind {
            Kind::Point => {
                let (lat, lon) = pack.points(name)?;
                if lat.is_empty() {
                    continue;
                }
                let lat: Vec<f64> = lat.iter().map(|&v| f64::from(v) / 1e7).collect();
                let lon: Vec<f64> = lon.iter().map(|&v| f64::from(v) / 1e7).collect();
                let tree = PointIndex::tree(&lat, &lon).map_err(|e| Error::Format(format!("{name}: {e}")))?;
                let m = (tree.links.len() / LINK) as u64;
                out.push(section(
                    "kd/order",
                    Dtype::U4,
                    vec![tree.order.len() as u64],
                    bytes_u32(&tree.order),
                ));
                let boxes: Vec<u8> = tree.boxes.iter().flat_map(|x| x.to_le_bytes()).collect();
                out.push(section("kd/box", Dtype::F4, vec![m, BOX as u64], boxes));
                out.push(section(
                    "kd/node",
                    Dtype::U4,
                    vec![m, LINK as u64],
                    bytes_u32(&tree.links),
                ));
            }
            Kind::Polygon => {
                let layer = pack.polygon_layer(name)?;
                let tree = layer.built_top();
                if let Some(e) = pack.take_read_error() {
                    return Err(e);
                }
                let (cap, meta, kids) = tree.arrays();
                let m = (meta.len() / META) as u64;
                if m == 0 {
                    continue;
                }
                out.push(section(
                    "edges/cap",
                    Dtype::F8,
                    vec![m, CAP as u64],
                    bytes_f64(cap),
                ));
                out.push(section(
                    "edges/node",
                    Dtype::U4,
                    vec![m, META as u64],
                    bytes_u32(meta),
                ));
                out.push(section(
                    "edges/kids",
                    Dtype::U4,
                    vec![kids.len() as u64],
                    bytes_u32(kids),
                ));
            }
            _ => {}
        }
    }
    Ok(out)
}
