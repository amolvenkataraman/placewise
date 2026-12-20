//! A Mapbox Vector Tile 2.1 encoder: layers of points and polygons in tile coordinates, with
//! string and number properties, written as the protobuf the specification gives
//! (<https://github.com/mapbox/vector-tile-spec/tree/master/2.1>). The Sandbox's map draws what
//! [`crate::tiles`] encodes with it (docs/sandbox.md, "How it works").

use std::collections::BTreeMap;

/// A property value.
#[derive(Clone, Debug, PartialEq)]
pub enum Value {
    Str(String),
    Num(f64),
}

/// A property value as the key table of a layer holds it (f64 by its bits, so it can be a key).
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum ValueKey {
    Str(String),
    Num(u64),
}

/// One layer of a tile, filled feature by feature.
pub struct Layer {
    name: String,
    extent: u32,
    keys: Vec<String>,
    key_index: BTreeMap<String, u32>,
    values: Vec<ValueKey>,
    value_index: BTreeMap<ValueKey, u32>,
    features: Vec<u8>,
    count: usize,
}

/// A polygon ring or a point, in tile coordinates.
pub type Ring = Vec<(i32, i32)>;

fn varint(out: &mut Vec<u8>, mut v: u64) {
    while v >= 0x80 {
        out.push((v as u8) | 0x80);
        v >>= 7;
    }
    out.push(v as u8);
}

fn tag(out: &mut Vec<u8>, field: u32, wire: u8) {
    varint(out, u64::from(field << 3 | u32::from(wire)));
}

fn bytes_field(out: &mut Vec<u8>, field: u32, bytes: &[u8]) {
    tag(out, field, 2);
    varint(out, bytes.len() as u64);
    out.extend_from_slice(bytes);
}

fn zigzag(v: i32) -> u32 {
    ((v << 1) ^ (v >> 31)) as u32
}

fn command(id: u32, count: usize) -> u32 {
    (id & 7) | ((count as u32) << 3)
}

/// Twice the signed area of a ring (shoelace), in tile units; positive is clockwise on screen
/// (y down), which MVT asks of exterior rings.
pub fn area2(ring: &[(i32, i32)]) -> i64 {
    let n = ring.len();
    let mut s: i64 = 0;
    for i in 0..n {
        let (x0, y0) = ring[i];
        let (x1, y1) = ring[(i + 1) % n];
        s += i64::from(x0) * i64::from(y1) - i64::from(x1) * i64::from(y0);
    }
    s
}

impl Layer {
    pub fn new(name: &str, extent: u32) -> Self {
        Self {
            name: name.to_string(),
            extent,
            keys: Vec::new(),
            key_index: BTreeMap::new(),
            values: Vec::new(),
            value_index: BTreeMap::new(),
            features: Vec::new(),
            count: 0,
        }
    }

    pub fn is_empty(&self) -> bool {
        self.count == 0
    }

    fn tags(&mut self, props: &[(&str, Value)]) -> Vec<u32> {
        let mut tags = Vec::with_capacity(props.len() * 2);
        for (k, v) in props {
            let ki = match self.key_index.get(*k) {
                Some(&i) => i,
                None => {
                    let i = self.keys.len() as u32;
                    self.keys.push((*k).to_string());
                    self.key_index.insert((*k).to_string(), i);
                    i
                }
            };
            let vk = match v {
                Value::Str(s) => ValueKey::Str(s.clone()),
                Value::Num(n) => ValueKey::Num(n.to_bits()),
            };
            let vi = match self.value_index.get(&vk) {
                Some(&i) => i,
                None => {
                    let i = self.values.len() as u32;
                    self.values.push(vk.clone());
                    self.value_index.insert(vk, i);
                    i
                }
            };
            tags.push(ki);
            tags.push(vi);
        }
        tags
    }

    fn feature(&mut self, id: u64, props: &[(&str, Value)], kind: u32, geometry: &[u32]) {
        let tags = self.tags(props);
        let mut f = Vec::new();
        tag(&mut f, 1, 0);
        varint(&mut f, id);
        let mut packed = Vec::new();
        for t in tags {
            varint(&mut packed, u64::from(t));
        }
        bytes_field(&mut f, 2, &packed);
        tag(&mut f, 3, 0);
        varint(&mut f, u64::from(kind));
        let mut packed = Vec::new();
        for &g in geometry {
            varint(&mut packed, u64::from(g));
        }
        bytes_field(&mut f, 4, &packed);
        bytes_field(&mut self.features, 2, &f);
        self.count += 1;
    }

    /// A point feature.
    pub fn point(&mut self, id: u64, (x, y): (i32, i32), props: &[(&str, Value)]) {
        let geometry = [command(1, 1), zigzag(x), zigzag(y)];
        self.feature(id, props, 1, &geometry);
    }

    /// A polygon feature: its rings, each exterior followed by its holes, each ring open (the
    /// last vertex is not the first again). Exterior rings are made clockwise and holes
    /// anticlockwise; rings of under three vertices or no area are left out, and so is a feature
    /// with no exterior ring left.
    pub fn polygon(&mut self, id: u64, rings: &[(bool, Ring)], props: &[(&str, Value)]) {
        let mut geometry = Vec::new();
        let (mut cx, mut cy) = (0i32, 0i32);
        let mut exterior = false;
        let mut skipping = false;
        for (outer, ring) in rings {
            let a = area2(ring);
            if ring.len() < 3 || a == 0 {
                skipping |= *outer;
                continue;
            }
            if *outer {
                skipping = false;
                exterior = true;
            } else if skipping || !exterior {
                continue;
            }
            let reversed = (a > 0) != *outer;
            let at = |i: usize| {
                if reversed {
                    ring[ring.len() - 1 - i]
                } else {
                    ring[i]
                }
            };
            let (x0, y0) = at(0);
            geometry.push(command(1, 1));
            geometry.push(zigzag(x0 - cx));
            geometry.push(zigzag(y0 - cy));
            (cx, cy) = (x0, y0);
            geometry.push(command(2, ring.len() - 1));
            for i in 1..ring.len() {
                let (x, y) = at(i);
                geometry.push(zigzag(x - cx));
                geometry.push(zigzag(y - cy));
                (cx, cy) = (x, y);
            }
            geometry.push(command(7, 1));
        }
        if exterior && !geometry.is_empty() {
            self.feature(id, props, 3, &geometry);
        }
    }

    /// The layer's protobuf message.
    fn encode(&self) -> Vec<u8> {
        let mut out = Vec::new();
        tag(&mut out, 15, 0);
        varint(&mut out, 2);
        bytes_field(&mut out, 1, self.name.as_bytes());
        out.extend_from_slice(&self.features);
        for k in &self.keys {
            bytes_field(&mut out, 3, k.as_bytes());
        }
        for v in &self.values {
            let mut m = Vec::new();
            match v {
                ValueKey::Str(s) => bytes_field(&mut m, 1, s.as_bytes()),
                ValueKey::Num(bits) => {
                    tag(&mut m, 3, 1);
                    m.extend_from_slice(&bits.to_le_bytes());
                }
            }
            bytes_field(&mut out, 4, &m);
        }
        tag(&mut out, 5, 0);
        varint(&mut out, u64::from(self.extent));
        out
    }
}

/// A tile of the layers that have features.
pub fn tile(layers: &[Layer]) -> Vec<u8> {
    let mut out = Vec::new();
    for l in layers.iter().filter(|l| !l.is_empty()) {
        bytes_field(&mut out, 3, &l.encode());
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn zigzag_and_commands() {
        assert_eq!(zigzag(0), 0);
        assert_eq!(zigzag(-1), 1);
        assert_eq!(zigzag(1), 2);
        assert_eq!(command(1, 1), 9);
        assert_eq!(command(7, 1), 15);
    }

    #[test]
    fn a_square_is_written_clockwise() {
        let mut l = Layer::new("x", 4096);
        // anticlockwise on screen: reversed for an exterior ring
        let ring = vec![(0, 0), (0, 10), (10, 10), (10, 0)];
        assert!(area2(&ring) < 0);
        l.polygon(7, &[(true, ring)], &[("name", Value::Str("a".into()))]);
        assert_eq!(l.count, 1);
        let bytes = tile(&[l]);
        assert_eq!(bytes[0], 0x1a); // field 3, length-delimited
        // the empty layer is left out
        assert!(tile(&[Layer::new("empty", 4096)]).is_empty());
    }

    #[test]
    fn degenerate_rings_are_dropped() {
        let mut l = Layer::new("x", 4096);
        l.polygon(1, &[(true, vec![(0, 0), (5, 5)])], &[]);
        l.polygon(2, &[(true, vec![(0, 0), (5, 5), (10, 10)])], &[]);
        assert!(l.is_empty());
    }
}
