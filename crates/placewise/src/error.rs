//! What can go wrong.

use core::fmt;

/// Why a call has no answer.
#[derive(Debug, Clone, PartialEq)]
#[non_exhaustive]
pub enum Error {
    /// The caller asked for something that isn't: a latitude past a pole, an area without an
    /// inside, an unknown worldview, country or rule.
    Invalid(String),
    /// A pack couldn't be read, or isn't one.
    Pack(placewise_pack::Error),
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Invalid(m) => f.write_str(m),
            Self::Pack(e) => e.fmt(f),
        }
    }
}

impl core::error::Error for Error {
    fn source(&self) -> Option<&(dyn core::error::Error + 'static)> {
        match self {
            Self::Invalid(_) => None,
            Self::Pack(e) => Some(e),
        }
    }
}

impl From<String> for Error {
    fn from(m: String) -> Self {
        Self::Invalid(m)
    }
}

impl From<&str> for Error {
    fn from(m: &str) -> Self {
        Self::Invalid(m.into())
    }
}

impl From<placewise_pack::Error> for Error {
    fn from(e: placewise_pack::Error) -> Self {
        Self::Pack(e)
    }
}

impl From<placewise_search::Error> for Error {
    fn from(e: placewise_search::Error) -> Self {
        match e {
            placewise_search::Error::Pack(e) => Self::Pack(e),
            other => Self::Invalid(other.to_string()),
        }
    }
}

impl From<placewise_engine::overrides::Unreadable> for Error {
    fn from(e: placewise_engine::overrides::Unreadable) -> Self {
        Self::Invalid(e.to_string())
    }
}
