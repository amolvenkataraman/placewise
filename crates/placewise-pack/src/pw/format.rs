//! The bytes of a schema-3 file (docs/pack-format.md, "Schema 3"): the header, the directory and
//! its section entries and frame tables, parsed and checked before anything else is trusted.

use sha2::{Digest, Sha256};

use crate::array::Dtype;
use crate::error::Error;

/// The first 8 bytes of every schema-3 file: `\x89PWP\r\n\x1a\n`.
pub const MAGIC: [u8; 8] = *b"\x89PWP\r\n\x1a\n";
/// The schema this module reads and writes.
pub const SCHEMA: u16 = 3;
/// Size of the fixed header.
pub const HEADER_BYTES: usize = 64;
/// Size of one directory entry.
pub const ENTRY_BYTES: usize = 96;
/// Size of the directory's fixed part (four u32 counts).
pub const DIR_FIXED: usize = 16;
/// Raw sections start on multiples of this.
pub const ALIGN: u64 = 64;
/// Header flag: every section is stored raw (the installed, inflated form).
pub const FLAG_INFLATED: u16 = 1;
/// Flags this reader knows.
pub const KNOWN_FLAGS: u16 = FLAG_INFLATED;
/// The longest frame hash: a whole SHA-256.
pub const MAX_FRAME_HASH: usize = 32;
/// The longest a directory may be (a guard against a corrupt length; the largest pack's is
/// a few hundred KB).
pub const MAX_DIRECTORY: u64 = 256 << 20;
/// The name of the manifest section (always entry 0).
pub const MANIFEST: &str = "manifest";

/// What a section's bytes are.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SectionType {
    /// A typed array.
    Array(Dtype),
    /// UTF-8 text (a layer's NUL-terminated strings, the search keys).
    Utf8,
    /// One JSON document.
    Json,
    /// Opaque bytes (a zstd dictionary, varint postings).
    Bytes,
}

impl SectionType {
    /// The type of a directory `dtype` code.
    pub fn from_code(code: u8) -> Option<Self> {
        Some(match code {
            0 => Self::Array(Dtype::U1),
            1 => Self::Array(Dtype::I1),
            2 => Self::Array(Dtype::U2),
            3 => Self::Array(Dtype::I2),
            4 => Self::Array(Dtype::U4),
            5 => Self::Array(Dtype::I4),
            6 => Self::Array(Dtype::U8),
            7 => Self::Array(Dtype::I8),
            8 => Self::Array(Dtype::F4),
            9 => Self::Array(Dtype::F8),
            10 => Self::Array(Dtype::Bool),
            11 => Self::Utf8,
            12 => Self::Json,
            13 => Self::Bytes,
            _ => return None,
        })
    }

    /// The directory `dtype` code of this type.
    pub fn code(self) -> u8 {
        match self {
            Self::Array(d) => match d {
                Dtype::U1 => 0,
                Dtype::I1 => 1,
                Dtype::U2 => 2,
                Dtype::I2 => 3,
                Dtype::U4 => 4,
                Dtype::I4 => 5,
                Dtype::U8 => 6,
                Dtype::I8 => 7,
                Dtype::F4 => 8,
                Dtype::F8 => 9,
                Dtype::Bool => 10,
            },
            Self::Utf8 => 11,
            Self::Json => 12,
            Self::Bytes => 13,
        }
    }

    /// Bytes per element (1 for text and bytes).
    pub fn element_size(self) -> usize {
        match self {
            Self::Array(d) => d.size(),
            _ => 1,
        }
    }
}

/// How a section's bytes are stored.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Codec {
    /// As they are, 64-byte aligned.
    Raw,
    /// Independent zstd frames.
    Zstd,
    /// Per frame: delta, zigzag and byte planes, then zstd.
    DeltaZstd,
    /// zstd frames against a dictionary section.
    ZstdDict,
    /// Delta, zigzag and byte planes, then zstd against a dictionary section.
    DeltaZstdDict,
}

impl Codec {
    /// The codec of a directory `codec` code.
    pub fn from_code(code: u8) -> Option<Self> {
        Some(match code {
            0 => Self::Raw,
            1 => Self::Zstd,
            2 => Self::DeltaZstd,
            3 => Self::ZstdDict,
            4 => Self::DeltaZstdDict,
            _ => return None,
        })
    }

    /// The directory `codec` code.
    pub fn code(self) -> u8 {
        match self {
            Self::Raw => 0,
            Self::Zstd => 1,
            Self::DeltaZstd => 2,
            Self::ZstdDict => 3,
            Self::DeltaZstdDict => 4,
        }
    }

    /// Whether its frames are delta-coded.
    pub fn delta(self) -> bool {
        matches!(self, Self::DeltaZstd | Self::DeltaZstdDict)
    }

    /// Whether its frames need a dictionary.
    pub fn uses_dict(self) -> bool {
        matches!(self, Self::ZstdDict | Self::DeltaZstdDict)
    }
}

/// One frame of a framed section.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Frame {
    /// Where its stored bytes start in the file.
    pub offset: u64,
    /// How many stored bytes.
    pub length: u32,
    /// The first `frame_hash_bytes` bytes of the SHA-256 of its stored bytes.
    pub hash: Box<[u8]>,
}

/// One section as the directory describes it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Section {
    pub name: String,
    pub ty: SectionType,
    pub codec: Codec,
    /// Rows, then the width of a row for 2-D sections.
    pub shape: Vec<u64>,
    /// Codecs 3 and 4: the directory index of the dictionary section.
    pub dict: u16,
    /// Raw: where the bytes start; framed: where the first frame starts.
    pub offset: u64,
    pub stored_length: u64,
    pub raw_length: u64,
    /// Raw bytes per frame (0 for raw).
    pub frame_bytes: u32,
    pub frames: Vec<Frame>,
    /// SHA-256 of the raw bytes, whatever the codec.
    pub sha256: [u8; 32],
}

impl Section {
    /// Raw bytes of one element (one row for 2-D sections).
    pub fn row_bytes(&self) -> u64 {
        self.ty.element_size() as u64 * self.shape.get(1).copied().unwrap_or(1).max(1)
    }

    /// The frames holding raw bytes `start..end`, as a range of frame numbers.
    pub fn frames_for(&self, start: u64, end: u64) -> core::ops::Range<usize> {
        if self.codec == Codec::Raw || end <= start || self.frame_bytes == 0 {
            return 0..0;
        }
        let fb = u64::from(self.frame_bytes);
        (start / fb) as usize..end.div_ceil(fb) as usize
    }

    /// Raw bytes of frame k.
    pub fn frame_raw_len(&self, k: usize) -> usize {
        let fb = u64::from(self.frame_bytes);
        let start = k as u64 * fb;
        (self.raw_length.saturating_sub(start)).min(fb) as usize
    }
}

/// The parsed header and directory of a schema-3 file.
#[derive(Debug, Clone)]
pub struct Directory {
    pub flags: u16,
    /// Bytes from the start of the file to the end of the directory.
    pub head_bytes: u64,
    pub dir_sha256: [u8; 32],
    pub frame_hash_bytes: usize,
    pub sections: Vec<Section>,
}

fn u16_at(b: &[u8], at: usize) -> u16 {
    u16::from_le_bytes([b[at], b[at + 1]])
}

fn u32_at(b: &[u8], at: usize) -> u32 {
    u32::from_le_bytes(b[at..at + 4].try_into().expect("4 bytes"))
}

fn u64_at(b: &[u8], at: usize) -> u64 {
    u64::from_le_bytes(b[at..at + 8].try_into().expect("8 bytes"))
}

/// Whether `name` is a valid section name: `[a-z0-9_]+(/[A-Za-z0-9_.@-]+)*`.
pub fn valid_name(name: &str) -> bool {
    let mut parts = name.split('/');
    let first = parts.next().unwrap_or("");
    !first.is_empty()
        && first
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
        && parts.all(|p| {
            !p.is_empty()
                && p != "."
                && p != ".."
                && p.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"_.@-".contains(&b))
        })
}

/// The header's fields: (flags, directory length, directory hash); checks the magic, schema,
/// flags and fixed sizes.
pub fn parse_header(head: &[u8]) -> Result<(u16, u64, [u8; 32]), Error> {
    if head.len() < HEADER_BYTES || head[..8] != MAGIC {
        return Err(Error::Format("not a schema-3 pack (bad magic)".into()));
    }
    let schema = u16_at(head, 8);
    if schema != SCHEMA {
        return Err(Error::Format(format!(
            "pack schema {schema} is not supported; this reader reads schemas 1, 2 and 3"
        )));
    }
    let flags = u16_at(head, 10);
    if flags & !KNOWN_FLAGS != 0 {
        return Err(Error::Format(format!("unknown header flags {flags:#06x}")));
    }
    let header_bytes = u32_at(head, 12);
    let dir_offset = u64_at(head, 16);
    if header_bytes as usize != HEADER_BYTES || dir_offset != HEADER_BYTES as u64 {
        return Err(Error::Format(format!(
            "header of {header_bytes} bytes with its directory at {dir_offset}, expected 64 and 64"
        )));
    }
    let dir_length = u64_at(head, 24);
    if dir_length > MAX_DIRECTORY || dir_length < DIR_FIXED as u64 {
        return Err(Error::Format(format!("directory of {dir_length} bytes")));
    }
    let sha: [u8; 32] = head[32..64].try_into().expect("32 bytes");
    Ok((flags, dir_length, sha))
}

/// Parse and check the directory (`dir`, its bytes, already read) of a file of `file_size` bytes.
pub fn parse_directory(
    flags: u16,
    dir: &[u8],
    dir_sha: [u8; 32],
    file_size: u64,
) -> Result<Directory, Error> {
    let bad = |m: String| Error::Format(format!("pack directory: {m}"));
    if Sha256::digest(dir)[..] != dir_sha[..] {
        return Err(Error::Integrity(
            "pack directory: sha256 mismatch (corrupt or modified)".into(),
        ));
    }
    if dir.len() < DIR_FIXED {
        return Err(bad("too short".into()));
    }
    let count = u32_at(dir, 0) as usize;
    let names_len = u32_at(dir, 4) as usize;
    let frames_len = u32_at(dir, 8) as usize;
    let hash_bytes = u32_at(dir, 12) as usize;
    if !(1..=MAX_FRAME_HASH).contains(&hash_bytes) {
        return Err(bad(format!("frame hashes of {hash_bytes} bytes")));
    }
    let expected =
        (DIR_FIXED as u64) + count as u64 * ENTRY_BYTES as u64 + names_len as u64 + frames_len as u64;
    if expected != dir.len() as u64 {
        return Err(bad(format!("{} bytes, its counts say {expected}", dir.len())));
    }
    let names_at = DIR_FIXED + count * ENTRY_BYTES;
    let names = &dir[names_at..names_at + names_len];
    let frames = &dir[names_at + names_len..];
    let frame_entry = 12 + hash_bytes;
    let head_bytes = HEADER_BYTES as u64 + dir.len() as u64;
    let inflated = flags & FLAG_INFLATED != 0;
    let mut sections = Vec::with_capacity(count);
    let mut frame_at = 0usize;
    let mut seen = std::collections::BTreeSet::new();
    for i in 0..count {
        let e = &dir[DIR_FIXED + i * ENTRY_BYTES..DIR_FIXED + (i + 1) * ENTRY_BYTES];
        let (noff, nlen) = (u32_at(e, 0) as usize, u16_at(e, 4) as usize);
        let name = names
            .get(noff..noff + nlen)
            .and_then(|b| core::str::from_utf8(b).ok())
            .filter(|n| valid_name(n))
            .ok_or_else(|| bad(format!("entry {i} has a bad name")))?
            .to_string();
        if !seen.insert(name.clone()) {
            return Err(bad(format!("section {name:?} appears twice")));
        }
        let ty = SectionType::from_code(e[6]).ok_or_else(|| bad(format!("{name}: dtype {}", e[6])))?;
        let codec = Codec::from_code(e[7]).ok_or_else(|| bad(format!("{name}: codec {}", e[7])))?;
        let ndim = e[8];
        let dict = u16_at(e, 10);
        let shape = match ndim {
            1 => vec![u64_at(e, 12)],
            2 => vec![u64_at(e, 12), u64_at(e, 20)],
            _ => return Err(bad(format!("{name}: {ndim} dimensions"))),
        };
        let offset = u64_at(e, 28);
        let stored_length = u64_at(e, 36);
        let raw_length = u64_at(e, 44);
        let frame_bytes = u32_at(e, 52);
        let frame_count = u32_at(e, 56) as usize;
        let sha256: [u8; 32] = e[60..92].try_into().expect("32 bytes");
        let size = ty.element_size() as u64;
        let elements = shape.iter().try_fold(1u64, |a, &d| a.checked_mul(d));
        if elements.and_then(|n| n.checked_mul(size)) != Some(raw_length) {
            return Err(bad(format!(
                "{name}: shape {shape:?} doesn't make {raw_length} bytes"
            )));
        }
        if (i == 0) != (name == MANIFEST) || (i == 0 && (ty != SectionType::Json || codec != Codec::Raw)) {
            return Err(bad("the first section must be the raw JSON manifest".into()));
        }
        if inflated && codec != Codec::Raw {
            return Err(bad(format!("{name}: compressed in an inflated pack")));
        }
        if codec.uses_dict() && (dict == 0 || dict as usize >= count) {
            return Err(bad(format!("{name}: dictionary {dict}")));
        }
        if codec.delta() && !matches!(ty.element_size(), 2 | 4 | 8) {
            return Err(bad(format!("{name}: delta codec on {ty:?}")));
        }
        let mut frame_list = Vec::new();
        if codec == Codec::Raw {
            if frame_bytes != 0 || frame_count != 0 || stored_length != raw_length {
                return Err(bad(format!("{name}: raw with frames")));
            }
            if raw_length > 0 && (!offset.is_multiple_of(ALIGN) || offset < head_bytes) {
                return Err(bad(format!(
                    "{name}: raw bytes at {offset}, not 64-byte aligned after the directory"
                )));
            }
            if offset.checked_add(raw_length).is_none_or(|end| end > file_size) {
                return Err(bad(format!("{name}: past the end of the file")));
            }
        } else {
            let row = size * shape.get(1).copied().unwrap_or(1).max(1);
            if frame_bytes == 0 || !u64::from(frame_bytes).is_multiple_of(row.max(1)) {
                return Err(bad(format!("{name}: frames of {frame_bytes} bytes")));
            }
            if raw_length.div_ceil(u64::from(frame_bytes)) != frame_count as u64 {
                return Err(bad(format!(
                    "{name}: {frame_count} frames for {raw_length} bytes"
                )));
            }
            let mut stored = 0u64;
            for _ in 0..frame_count {
                let f = frames
                    .get(frame_at..frame_at + frame_entry)
                    .ok_or_else(|| bad(format!("{name}: frame table past its end")))?;
                frame_at += frame_entry;
                let (off, len) = (u64_at(f, 0), u32_at(f, 8));
                if off < head_bytes || off.checked_add(u64::from(len)).is_none_or(|end| end > file_size) {
                    return Err(bad(format!("{name}: a frame outside the file")));
                }
                stored += u64::from(len);
                frame_list.push(Frame {
                    offset: off,
                    length: len,
                    hash: f[12..].into(),
                });
            }
            if stored != stored_length {
                return Err(bad(format!(
                    "{name}: frames of {stored} bytes, stored length {stored_length}"
                )));
            }
        }
        sections.push(Section {
            name,
            ty,
            codec,
            shape,
            dict,
            offset,
            stored_length,
            raw_length,
            frame_bytes,
            frames: frame_list,
            sha256,
        });
    }
    if frame_at != frames.len() {
        return Err(bad("frame tables longer than their sections".into()));
    }
    for s in &sections {
        if s.codec.uses_dict() {
            let d = &sections[s.dict as usize];
            if d.codec != Codec::Raw || d.ty != SectionType::Bytes || !d.name.starts_with("dict/") {
                return Err(bad(format!("{}: section {} is not a dictionary", s.name, d.name)));
            }
        }
    }
    Ok(Directory {
        flags,
        head_bytes,
        dir_sha256: dir_sha,
        frame_hash_bytes: hash_bytes,
        sections,
    })
}

/// The bytes of a directory: the inverse of [`parse_directory`] (the writer's and the
/// inflater's), sections in the order given.
pub fn encode_directory(sections: &[Section], frame_hash_bytes: usize) -> Vec<u8> {
    let mut names = Vec::new();
    let mut entries = Vec::with_capacity(sections.len() * ENTRY_BYTES);
    let mut frames = Vec::new();
    for s in sections {
        let name_offset = names.len() as u32;
        names.extend_from_slice(s.name.as_bytes());
        let mut e = [0u8; ENTRY_BYTES];
        e[0..4].copy_from_slice(&name_offset.to_le_bytes());
        e[4..6].copy_from_slice(&(s.name.len() as u16).to_le_bytes());
        e[6] = s.ty.code();
        e[7] = s.codec.code();
        e[8] = s.shape.len() as u8;
        e[10..12].copy_from_slice(&s.dict.to_le_bytes());
        e[12..20].copy_from_slice(&s.shape[0].to_le_bytes());
        e[20..28].copy_from_slice(&s.shape.get(1).copied().unwrap_or(0).to_le_bytes());
        e[28..36].copy_from_slice(&s.offset.to_le_bytes());
        e[36..44].copy_from_slice(&s.stored_length.to_le_bytes());
        e[44..52].copy_from_slice(&s.raw_length.to_le_bytes());
        e[52..56].copy_from_slice(&s.frame_bytes.to_le_bytes());
        e[56..60].copy_from_slice(&(s.frames.len() as u32).to_le_bytes());
        e[60..92].copy_from_slice(&s.sha256);
        entries.extend_from_slice(&e);
        for f in &s.frames {
            frames.extend_from_slice(&f.offset.to_le_bytes());
            frames.extend_from_slice(&f.length.to_le_bytes());
            let mut h = f.hash.to_vec();
            h.resize(frame_hash_bytes, 0);
            frames.extend_from_slice(&h);
        }
    }
    let mut dir = Vec::with_capacity(DIR_FIXED + entries.len() + names.len() + frames.len());
    dir.extend_from_slice(&(sections.len() as u32).to_le_bytes());
    dir.extend_from_slice(&(names.len() as u32).to_le_bytes());
    dir.extend_from_slice(&(frames.len() as u32).to_le_bytes());
    dir.extend_from_slice(&(frame_hash_bytes as u32).to_le_bytes());
    dir.extend_from_slice(&entries);
    dir.extend_from_slice(&names);
    dir.extend_from_slice(&frames);
    dir
}

/// The 64-byte header for a directory.
pub fn encode_header(flags: u16, dir: &[u8]) -> [u8; HEADER_BYTES] {
    let mut h = [0u8; HEADER_BYTES];
    h[..8].copy_from_slice(&MAGIC);
    h[8..10].copy_from_slice(&SCHEMA.to_le_bytes());
    h[10..12].copy_from_slice(&flags.to_le_bytes());
    h[12..16].copy_from_slice(&(HEADER_BYTES as u32).to_le_bytes());
    h[16..24].copy_from_slice(&(HEADER_BYTES as u64).to_le_bytes());
    h[24..32].copy_from_slice(&(dir.len() as u64).to_le_bytes());
    h[32..64].copy_from_slice(&Sha256::digest(dir));
    h
}

/// `n` rounded up to a multiple of [`ALIGN`].
pub fn align(n: u64) -> u64 {
    n.div_ceil(ALIGN) * ALIGN
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn section_names() {
        for good in [
            "manifest",
            "cities/col/name",
            "search/ids/cities",
            "dict/col-i4",
            "a/col/id.except_rows",
        ] {
            assert!(valid_name(good), "{good}");
        }
        for bad in ["", "Cities", "a//b", "a/../b", "/a", "a/b c", "a/"] {
            assert!(!valid_name(bad), "{bad}");
        }
    }

    #[test]
    fn codes_round_trip() {
        for c in 0..14 {
            assert_eq!(SectionType::from_code(c).unwrap().code(), c);
        }
        assert!(SectionType::from_code(14).is_none());
        for c in 0..5 {
            assert_eq!(Codec::from_code(c).unwrap().code(), c);
        }
        assert!(Codec::from_code(5).is_none());
    }
}
