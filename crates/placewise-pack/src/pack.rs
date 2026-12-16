//! An open pack: its manifest, its layers, and what it keeps across queries.

use std::borrow::Cow;

use crate::container::{Container, ContainerExt};
use crate::error::Error;
use crate::layer::{Layer, LayerCache};
use crate::manifest::{Kind, LayerMeta, PackManifest};
use crate::names::NameIndex;
use crate::nametables::{NamesMeta, NamesTable};
use crate::polygon::PolygonLayer;

/// A point layer's latitudes and longitudes, e7.
pub type Coords<'a> = (Cow<'a, [i32]>, Cow<'a, [i32]>);

/// A pack opened over a [`Container`]: the manifests are read at open, nothing else until a
/// layer is asked for.
pub struct Pack<C> {
    container: C,
    manifest: PackManifest,
    layers: Vec<LayerMeta>,
    caches: Vec<LayerCache>,
}

impl<C: Container> Pack<C> {
    /// Open a pack: read `pack.json` and every layer's `layer.json`.
    pub fn open(container: C) -> Result<Self, Error> {
        let doc = container
            .json("pack.json")?
            .ok_or_else(|| Error::Format("no pack.json".into()))?;
        let manifest = PackManifest::parse(doc)?;
        let mut layers = Vec::with_capacity(manifest.layers.len());
        for name in &manifest.layers {
            let path = format!("{name}/layer.json");
            let doc = container
                .json(&path)?
                .ok_or_else(|| Error::Format(format!("{path}: missing")))?;
            layers.push(LayerMeta::parse(doc)?);
        }
        let caches = layers.iter().map(|_| LayerCache::default()).collect();
        Ok(Self {
            container,
            manifest,
            layers,
            caches,
        })
    }

    /// The pack's `pack.json`.
    pub fn manifest(&self) -> &PackManifest {
        &self.manifest
    }

    /// The container it reads from.
    pub fn container(&self) -> &C {
        &self.container
    }

    /// Every layer's `layer.json`, in `pack.json` order.
    pub fn layers(&self) -> &[LayerMeta] {
        &self.layers
    }

    /// The layer called `name`.
    pub fn layer(&self, name: &str) -> Result<Layer<'_>, Error> {
        let i =
            self.layers.iter().position(|l| l.name == name).ok_or_else(|| {
                Error::NotFound(format!("pack {:?} has no layer {name:?}", self.manifest.name))
            })?;
        Ok(Layer {
            c: &self.container,
            meta: &self.layers[i],
            cache: &self.caches[i],
        })
    }

    /// The polygon layer called `name`.
    pub fn polygon_layer(&self, name: &str) -> Result<PolygonLayer<'_>, Error> {
        PolygonLayer::new(self.layer(name)?)
    }

    /// A point layer's coordinates (lat, lon), e7.
    pub fn points(&self, name: &str) -> Result<Coords<'_>, Error> {
        let layer = self.layer(name)?;
        if layer.meta.kind != Kind::Point {
            return Err(Error::Format(format!("layer {name:?} is not a point layer")));
        }
        let n = Some(layer.meta.count);
        let c = &self.container;
        Ok((
            c.vector(&format!("{name}/geom/lat"), n)?,
            c.vector(&format!("{name}/geom/lon"), n)?,
        ))
    }

    /// The pack's name index, None when it has none.
    pub fn names(&self) -> Result<Option<NameIndex<'_>>, Error> {
        NameIndex::open(&self.container)
    }

    /// The manifest's names metadata (docs/pack-format.md, "Names tables"), None without names
    /// tables (every schema-2 pack).
    pub fn names_meta(&self) -> Result<Option<NamesMeta>, Error> {
        NamesMeta::parse(&self.manifest.raw)
    }

    /// Layer `layer`'s names table (a location layer's, or a names pack's for a target layer),
    /// None when it has none.
    pub fn names_table(&self, layer: &str) -> Result<Option<NamesTable>, Error> {
        let Some(meta) = self.names_meta()? else {
            return Ok(None);
        };
        let rows = if meta.is_names_pack() {
            None
        } else {
            match self.layers.iter().find(|l| l.name == layer) {
                Some(l) => Some(l.count),
                None => return Ok(None),
            }
        };
        NamesTable::open(&self.container, &meta, layer, rows)
    }

    /// The first read that failed inside a query since the last call, if any. Queries that read
    /// a feature's geometry on demand (a compressed schema-3 pack, a range source) can't return
    /// an error, so a feature they couldn't read counts as containing nothing and having no
    /// borders, and the error waits here: a caller reading by range checks it after each query.
    pub fn take_read_error(&self) -> Option<Error> {
        self.caches.iter().find_map(LayerCache::take_error)
    }

    /// Re-check every byte against the pack's checksums; the error names the first bad part.
    pub fn verify(&self) -> Result<(), Error> {
        self.container.verify()
    }
}
