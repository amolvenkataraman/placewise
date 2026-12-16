//! Frame transforms: the delta codec's byte planes (both ways, so the writer shares them), and
//! zstd decoding with `ruzstd`, pure Rust on every target (wasm included).

use std::sync::Mutex;

use ruzstd::decoding::{Dictionary, FrameDecoder};

use crate::error::Error;

/// Codec 2's transform of one frame of `width`-byte little-endian integers: each value replaced
/// by its wrapping difference from the previous one (the first from 0), zigzag-encoded, then the
/// bytes split into planes (every value's first byte, then every value's second byte ...).
pub fn delta_planes(raw: &[u8], width: usize) -> Vec<u8> {
    let n = raw.len() / width;
    let mut out = vec![0u8; n * width];
    let mut prev: u64 = 0;
    for i in 0..n {
        let v = read_le(&raw[i * width..(i + 1) * width]);
        let d = v.wrapping_sub(prev) & mask(width);
        prev = v;
        let z = zigzag(d, width);
        for b in 0..width {
            out[b * n + i] = (z >> (8 * b)) as u8;
        }
    }
    out
}

/// The inverse of [`delta_planes`].
pub fn undelta_planes(planes: &[u8], width: usize) -> Vec<u8> {
    let n = planes.len() / width;
    let mut out = vec![0u8; n * width];
    let mut acc: u64 = 0;
    for i in 0..n {
        let mut z: u64 = 0;
        for b in 0..width {
            z |= u64::from(planes[b * n + i]) << (8 * b);
        }
        acc = acc.wrapping_add(unzigzag(z, width)) & mask(width);
        out[i * width..(i + 1) * width].copy_from_slice(&acc.to_le_bytes()[..width]);
    }
    out
}

fn mask(width: usize) -> u64 {
    if width >= 8 {
        u64::MAX
    } else {
        (1u64 << (8 * width)) - 1
    }
}

fn read_le(b: &[u8]) -> u64 {
    let mut x = [0u8; 8];
    x[..b.len()].copy_from_slice(b);
    u64::from_le_bytes(x)
}

/// (d << 1) ^ (d >> (w - 1)) in the width's two's complement.
fn zigzag(d: u64, width: usize) -> u64 {
    let bits = 8 * width as u32;
    let signed = ((d << (64 - bits)) as i64) >> (64 - bits); // sign-extend
    (((signed << 1) ^ (signed >> 63)) as u64) & mask(width)
}

fn unzigzag(z: u64, width: usize) -> u64 {
    ((z >> 1) ^ (z & 1).wrapping_neg()) & mask(width)
}

/// zstd decoders, each holding every dictionary of the pack, reused across frames (a decoder
/// keeps its dictionaries between frames; parsing one costs more than a small frame).
pub struct Decoders {
    dicts: Vec<Vec<u8>>,
    idle: Mutex<Vec<FrameDecoder>>,
}

impl Decoders {
    /// Decoders over these raw dictionaries (zstd dictionary format).
    pub fn new(dicts: Vec<Vec<u8>>) -> Result<Self, Error> {
        for d in &dicts {
            Dictionary::decode_dict(d).map_err(|e| Error::Format(format!("bad zstd dictionary: {e}")))?;
        }
        Ok(Self {
            dicts,
            idle: Mutex::new(Vec::new()),
        })
    }

    fn take(&self) -> Result<FrameDecoder, Error> {
        if let Some(d) = self.idle.lock().unwrap_or_else(|e| e.into_inner()).pop() {
            return Ok(d);
        }
        let mut dec = FrameDecoder::new();
        for raw in &self.dicts {
            let dict = Dictionary::decode_dict(raw)
                .map_err(|e| Error::Format(format!("bad zstd dictionary: {e}")))?;
            dec.add_dict(dict)
                .map_err(|e| Error::Format(format!("zstd dictionary: {e}")))?;
        }
        Ok(dec)
    }

    /// Decode one zstd frame of exactly `raw_len` bytes.
    pub fn decode(&self, stored: &[u8], raw_len: usize) -> Result<Vec<u8>, Error> {
        let mut dec = self.take()?;
        let mut out = Vec::with_capacity(raw_len);
        let done = dec.decode_all_to_vec(stored, &mut out);
        self.idle.lock().unwrap_or_else(|e| e.into_inner()).push(dec);
        done.map_err(|e| Error::Integrity(format!("zstd frame: {e}")))?;
        if out.len() != raw_len {
            return Err(Error::Integrity(format!(
                "zstd frame decoded to {} bytes, expected {raw_len}",
                out.len()
            )));
        }
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn delta_planes_round_trip() {
        let values: Vec<i32> = vec![0, 5, -3, i32::MAX, i32::MIN, 7, 7, 8];
        let raw: Vec<u8> = values.iter().flat_map(|v| v.to_le_bytes()).collect();
        let planes = delta_planes(&raw, 4);
        assert_eq!(planes.len(), raw.len());
        assert_eq!(undelta_planes(&planes, 4), raw);
        // zigzag of small differences: 0, 5 -> 10, -8 -> 15 ... first plane holds the low bytes
        assert_eq!(&planes[..3], &[0, 10, 15]);
        for width in [2usize, 8] {
            let raw: Vec<u8> = (0..64u8).map(|b| b.wrapping_mul(37)).collect();
            assert_eq!(undelta_planes(&delta_planes(&raw, width), width), raw);
        }
    }

    #[test]
    fn decodes_zstd() {
        let raw: Vec<u8> = (0..5000u32).flat_map(|v| (v / 7).to_le_bytes()).collect();
        let frame = ruzstd::encoding::compress_to_vec(&raw[..], ruzstd::encoding::CompressionLevel::Fastest);
        let d = Decoders::new(Vec::new()).unwrap();
        assert_eq!(d.decode(&frame, raw.len()).unwrap(), raw);
        assert!(d.decode(&frame, raw.len() - 1).is_err());
        assert!(d.decode(&frame[..frame.len() / 2], raw.len()).is_err());
    }
}
