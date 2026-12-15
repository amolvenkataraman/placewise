//! The NumPy `.npy` header (format 1.0, 2.0 and 3.0): an array's dtype, shape and data offset.
//! Packs store little-endian, C-order arrays (docs/pack-format.md); anything else is refused.

use crate::array::{ArrayInfo, Dtype};
use crate::error::Error;
use crate::source::ByteSource;

const MAGIC: &[u8; 6] = b"\x93NUMPY";

/// The array a `.npy` source holds (`what` names it in errors).
pub fn read_header(src: &(impl ByteSource + ?Sized), what: &str) -> Result<ArrayInfo, Error> {
    let bad = |why: &str| Error::Format(format!("{what}: not a pack .npy array ({why})"));
    let lead = src.bytes(0, 10.min(src.size() as usize))?;
    if lead.len() < 10 || &lead[..6] != MAGIC {
        return Err(bad("no .npy magic"));
    }
    let (len, start) = match lead[6] {
        1 => (u64::from(u16::from_le_bytes([lead[8], lead[9]])), 10u64),
        2 | 3 => {
            let b = src.bytes(8, 4)?;
            (u64::from(u32::from_le_bytes([b[0], b[1], b[2], b[3]])), 12u64)
        }
        v => return Err(bad(&format!("format version {v}"))),
    };
    let text = src.bytes(start, len as usize)?;
    let text = core::str::from_utf8(&text).map_err(|_| bad("header is not text"))?;
    let descr = quoted_value(text, "descr").ok_or_else(|| bad("no descr"))?;
    let dtype = Dtype::from_descr(descr).ok_or_else(|| bad(&format!("dtype {descr}")))?;
    match raw_value(text, "fortran_order") {
        Some(v) if v.starts_with("False") => {}
        _ => return Err(bad("not C order")),
    }
    let shape = shape(text).ok_or_else(|| bad("no shape"))?;
    let info = ArrayInfo {
        dtype,
        shape,
        offset: start + len,
    };
    let need = info.offset + info.byte_len()? as u64;
    if src.size() < need {
        return Err(bad(&format!("{} bytes, its shape needs {need}", src.size())));
    }
    Ok(info)
}

/// The text after `'key':`, spaces skipped.
fn raw_value<'t>(header: &'t str, key: &str) -> Option<&'t str> {
    let at = header.find(&format!("'{key}'"))? + key.len() + 2;
    let rest = header[at..].trim_start().strip_prefix(':')?;
    Some(rest.trim_start())
}

fn quoted_value<'t>(header: &'t str, key: &str) -> Option<&'t str> {
    let rest = raw_value(header, key)?;
    let quote = rest.chars().next().filter(|c| *c == '\'' || *c == '"')?;
    let rest = &rest[1..];
    Some(&rest[..rest.find(quote)?])
}

fn shape(header: &str) -> Option<Vec<u64>> {
    let rest = raw_value(header, "shape")?.strip_prefix('(')?;
    let inner = &rest[..rest.find(')')?];
    inner
        .split(',')
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(|s| s.trim_end_matches('L').parse().ok())
        .collect()
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    /// A `.npy` file (format 1.0, padded to 64 bytes as NumPy writes it) of `data`.
    pub(crate) fn npy(descr: &str, shape: &[usize], data: &[u8]) -> Vec<u8> {
        let dims: Vec<String> = shape.iter().map(ToString::to_string).collect();
        let shape = match dims.len() {
            1 => format!("({},)", dims[0]),
            _ => format!("({})", dims.join(", ")),
        };
        let mut header = format!("{{'descr': '{descr}', 'fortran_order': False, 'shape': {shape}, }}");
        while (10 + header.len() + 1) % 64 != 0 {
            header.push(' ');
        }
        header.push('\n');
        let mut out = MAGIC.to_vec();
        out.extend_from_slice(&[1, 0]);
        out.extend_from_slice(&(header.len() as u16).to_le_bytes());
        out.extend_from_slice(header.as_bytes());
        out.extend_from_slice(data);
        out
    }

    #[test]
    fn reads_numpy_headers() {
        let file = npy("<i4", &[3], &[0; 12]);
        let info = read_header(file.as_slice(), "x").unwrap();
        assert_eq!(info.dtype, Dtype::I4);
        assert_eq!(info.shape, vec![3]);
        assert_eq!(info.offset % 64, 0);
        let file = npy("<i4", &[2, 4], &[0; 32]);
        assert_eq!(read_header(file.as_slice(), "x").unwrap().shape, vec![2, 4]);
        let file = npy("<i8", &[0], &[]);
        assert!(read_header(file.as_slice(), "x").unwrap().is_empty());
    }

    #[test]
    fn refuses_what_packs_never_hold() {
        assert!(read_header(b"not numpy at all".as_slice(), "x").is_err());
        let file = npy(">i4", &[1], &[0; 4]);
        assert!(read_header(file.as_slice(), "x").is_err());
        let file = npy("<i4", &[3], &[0; 8]); // truncated
        assert!(read_header(file.as_slice(), "x").is_err());
        let mut fortran = npy("<i4", &[1], &[0; 4]);
        let at = fortran.windows(5).position(|w| w == b"False").unwrap();
        fortran[at..at + 5].copy_from_slice(b"True ");
        assert!(read_header(fortran.as_slice(), "x").is_err());
    }
}
