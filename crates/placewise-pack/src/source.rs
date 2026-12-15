//! Where a pack's bytes come from.

use core::fmt;

/// A read past the end of a [`ByteSource`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct OutOfRange {
    /// First byte asked for.
    pub offset: u64,
    /// Number of bytes asked for.
    pub len: usize,
    /// Size of the source.
    pub size: u64,
}

impl fmt::Display for OutOfRange {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            f,
            "read of {} bytes at {} is past the end ({} bytes)",
            self.len, self.offset, self.size
        )
    }
}

impl core::error::Error for OutOfRange {}

/// Random-access bytes: a whole pack, or the part of it a reader has fetched.
///
/// Implemented here for in-memory bytes; file maps and ranged fetchers implement it in the crates
/// that own them (`placewise-store`, the bindings), never in the core crates.
pub trait ByteSource {
    /// Total size in bytes.
    fn size(&self) -> u64;

    /// `len` bytes starting at `offset`, borrowed from the source.
    fn bytes(&self, offset: u64, len: usize) -> Result<&[u8], OutOfRange>;
}

impl ByteSource for [u8] {
    fn size(&self) -> u64 {
        self.len() as u64
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<&[u8], OutOfRange> {
        let out = OutOfRange {
            offset,
            len,
            size: self.size(),
        };
        let start = usize::try_from(offset).map_err(|_| out)?;
        let end = start.checked_add(len).ok_or(out)?;
        self.get(start..end).ok_or(out)
    }
}

impl<T: ByteSource + ?Sized> ByteSource for &T {
    fn size(&self) -> u64 {
        (**self).size()
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<&[u8], OutOfRange> {
        (**self).bytes(offset, len)
    }
}

impl ByteSource for Vec<u8> {
    fn size(&self) -> u64 {
        self.as_slice().size()
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<&[u8], OutOfRange> {
        self.as_slice().bytes(offset, len)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_within_bounds() {
        let data: &[u8] = b"placewise";
        assert_eq!(data.size(), 9);
        assert_eq!(data.bytes(5, 4).unwrap(), b"wise");
        assert_eq!(data.bytes(9, 0).unwrap(), b"");
    }

    #[test]
    fn refuses_reads_past_the_end() {
        let data = b"placewise".to_vec();
        let err = data.bytes(6, 4).unwrap_err();
        assert_eq!(
            err,
            OutOfRange {
                offset: 6,
                len: 4,
                size: 9
            }
        );
        assert!(data.bytes(u64::MAX, 1).is_err());
        assert!(data.bytes(1, usize::MAX).is_err());
    }

    #[test]
    fn static_bytes_are_a_source() {
        static PACK: &[u8] = b"PWPK";
        fn magic(src: impl ByteSource) -> [u8; 4] {
            src.bytes(0, 4).unwrap().try_into().unwrap()
        }
        assert_eq!(&magic(PACK), b"PWPK");
    }
}
