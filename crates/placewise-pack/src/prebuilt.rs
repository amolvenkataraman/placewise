//! Prebuilt indexes (docs/pack-format.md, "Prebuilt indexes"): the trees a reader would otherwise
//! build at runtime, computed here by the reader's own code so a pack can store them, and so a
//! reader that uses them answers exactly as one that builds them.
//!
//! - a point layer's k-d tree ([`crate::PointIndex`]): `<layer>/kd/order` (u4, n), `<layer>/kd/box`
//!   (f4, m x 6) and `<layer>/kd/node` (u4, m x 4);
//! - a polygon layer's tree over its features' border caps ([`crate::PolygonLayer`]'s distances):
//!   `<layer>/edges/cap` (f8, m x 4), `<layer>/edges/node` (u4, m x 3) and `<layer>/edges/kids`
//!   (u4);
//! - every feature's own border tree, one tree's arrays over the layer: `<layer>/ftree/start` (u4,
//!   n + 1), `<layer>/ftree/cap` (f8, m x 4), `<layer>/ftree/node` (u4, m x 3) and
//!   `<layer>/ftree/kids` (u4);
//! - every banded feature's point-in-polygon bands: `<layer>/pip/feature` (u4, n + 1),
//!   `<layer>/pip/start` (u4) and `<layer>/pip/edges` (u4).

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

/// A prebuilt index section's name within its layer.
const NAMES: [&str; 13] = [
    "kd/order",
    "kd/box",
    "kd/node",
    "edges/cap",
    "edges/node",
    "edges/kids",
    "ftree/start",
    "ftree/cap",
    "ftree/node",
    "ftree/kids",
    "pip/feature",
    "pip/start",
    "pip/edges",
];

/// Every name a prebuilt index section of `layer` may have.
pub fn section_names(layer: &str) -> [String; 13] {
    NAMES.map(|r| format!("{layer}/{r}"))
}

/// Whether section `name` is a prebuilt index section (`<layer>/kd/*`, `<layer>/edges/*`,
/// `<layer>/ftree/*`, `<layer>/pip/*`).
pub fn is_prebuilt(name: &str) -> bool {
    name.split_once('/')
        .is_some_and(|(_, rest)| NAMES.contains(&rest))
}

fn bytes_u32(v: &[u32]) -> Vec<u8> {
    v.iter().flat_map(|x| x.to_le_bytes()).collect()
}

fn bytes_f64(v: &[f64]) -> Vec<u8> {
    v.iter().flat_map(|x| x.to_le_bytes()).collect()
}

/// Which prebuilt indexes to build.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Which {
    /// the layers' trees: a point layer's k-d tree (`kd/*`), a polygon layer's tree over its
    /// features' border caps (`edges/*`)
    pub layer_trees: bool,
    /// every feature's own border tree (`ftree/*`) and point-in-polygon bands (`pip/*`)
    pub per_feature: bool,
    /// leave out what the pack holds already
    pub only_missing: bool,
}

impl Which {
    /// Every kind, whatever the pack holds.
    pub const ALL: Self = Self {
        layer_trees: true,
        per_feature: true,
        only_missing: false,
    };
    /// The layers' trees only (what a published pack carries).
    pub const LAYER_TREES: Self = Self {
        layer_trees: true,
        per_feature: false,
        only_missing: false,
    };
    /// Every kind the pack lacks (what an installer adds when it inflates a pack).
    pub const MISSING: Self = Self {
        layer_trees: true,
        per_feature: true,
        only_missing: true,
    };
}

/// The prebuilt index sections of every layer of `pack` that `which` asks for, built from its
/// points and vertices (never read from sections it may hold already). Empty layers get none.
pub fn sections<C: Container>(pack: &Pack<C>, which: Which) -> Result<Vec<Section>, Error> {
    let mut out = Vec::new();
    let has = |name: &str| -> Result<bool, Error> { Ok(pack.container().array_info(name)?.is_some()) };
    for meta in pack.layers() {
        let name = &meta.name;
        let want = |rel: &str, kind: bool| -> Result<bool, Error> {
            Ok(kind && !(which.only_missing && has(&format!("{name}/{rel}"))?))
        };
        let section = |rel: &str, dtype: Dtype, shape: Vec<u64>, data: Vec<u8>| Section {
            name: format!("{name}/{rel}"),
            dtype,
            shape,
            data,
        };
        match meta.kind {
            Kind::Point => {
                if !want("kd/order", which.layer_trees)? {
                    continue;
                }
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
                let (top, ftree, pip) = (
                    want("edges/cap", which.layer_trees)?,
                    want("ftree/start", which.per_feature)?,
                    want("pip/feature", which.per_feature)?,
                );
                if top {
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
                let u4 = |rel: &str, v: &[u32]| section(rel, Dtype::U4, vec![v.len() as u64], bytes_u32(v));
                if ftree {
                    let features = layer.built_features();
                    if let Some(e) = pack.take_read_error() {
                        return Err(e);
                    }
                    let (start, fcap, fmeta, fkids) = features.arrays();
                    let fm = (fmeta.len() / META) as u64;
                    if fm > 0 {
                        out.push(u4("ftree/start", start));
                        out.push(section(
                            "ftree/cap",
                            Dtype::F8,
                            vec![fm, CAP as u64],
                            bytes_f64(fcap),
                        ));
                        out.push(section(
                            "ftree/node",
                            Dtype::U4,
                            vec![fm, META as u64],
                            bytes_u32(fmeta),
                        ));
                        out.push(u4("ftree/kids", fkids));
                    }
                }
                if pip {
                    let (feature, bstart, edges) = layer.built_bands();
                    if let Some(e) = pack.take_read_error() {
                        return Err(e);
                    }
                    if !edges.is_empty() {
                        out.push(u4("pip/feature", &feature));
                        out.push(u4("pip/start", &bstart));
                        out.push(u4("pip/edges", &edges));
                    }
                }
            }
            _ => {}
        }
    }
    Ok(out)
}
