//! What can go wrong reading a pack.

use core::fmt;

use crate::source::ReadError;

/// A pack that can't be read, or doesn't match its own checksums.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Error {
    /// The bytes couldn't be read.
    Read(ReadError),
    /// Not a pack this reader understands: a missing or malformed manifest, an unknown schema, an
    /// array of the wrong type or shape.
    Format(String),
    /// A file is missing or doesn't match the size and SHA-256 the manifest records for it.
    Integrity(String),
    /// No such layer, field or feature.
    NotFound(String),
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Read(e) => e.fmt(f),
            Self::Format(msg) | Self::Integrity(msg) | Self::NotFound(msg) => f.write_str(msg),
        }
    }
}

impl core::error::Error for Error {}

impl From<ReadError> for Error {
    fn from(e: ReadError) -> Self {
        Self::Read(e)
    }
}

impl From<crate::source::OutOfRange> for Error {
    fn from(e: crate::source::OutOfRange) -> Self {
        Self::Read(e.into())
    }
}
