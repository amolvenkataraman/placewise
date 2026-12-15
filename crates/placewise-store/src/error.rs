//! Store errors. Messages are written for the person at the terminal: what went wrong and, where
//! there is one, what to do.

use std::fmt;
use std::io;

#[derive(Debug)]
pub enum Error {
    /// An argument that can't be right: a malformed pack name or version, `keep` below 1.
    Invalid(String),
    /// Anything else the store refuses: a malformed index, a pack the index doesn't offer.
    Store(String),
    /// A download or an installed pack doesn't match its checksums, or its archive is unsafe.
    Integrity(String),
    /// No candidate URL sent the pack (the fetcher failed, or sent more than the index says).
    Download(String),
    /// A pack uses a format version this store can't install.
    Unsupported(String),
    /// Installing needs a download and the caller allowed none (`InstallOptions::allow_download`).
    Offline(String),
    /// Another process holds the data directory's lock.
    Lock(String),
    /// The pack (or that version of it) isn't installed.
    NotInstalled { name: String, version: Option<String> },
    /// The fetcher asked to stop (`FetchError::fatal`): no other candidate is tried.
    Aborted(String),
    /// A file operation failed.
    Io(io::Error),
}

impl Error {
    pub(crate) fn io(context: impl fmt::Display, e: io::Error) -> Self {
        Self::Io(io::Error::new(e.kind(), format!("{context}: {e}")))
    }
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Invalid(m)
            | Self::Store(m)
            | Self::Integrity(m)
            | Self::Download(m)
            | Self::Unsupported(m)
            | Self::Offline(m)
            | Self::Lock(m)
            | Self::Aborted(m) => f.write_str(m),
            Self::NotInstalled { name, version } => {
                write!(f, "pack '{name}'")?;
                if let Some(v) = version {
                    write!(f, " version {v}")?;
                }
                f.write_str(" isn't installed")
            }
            Self::Io(e) => e.fmt(f),
        }
    }
}

impl std::error::Error for Error {}

impl From<io::Error> for Error {
    fn from(e: io::Error) -> Self {
        Self::Io(e)
    }
}
