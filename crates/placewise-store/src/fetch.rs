//! The one thing the store can't do itself: turn a URL into bytes. The application implements
//! [`Fetcher`] with its own networking (an HTTP client, a platform download service, files it
//! bundled), so this crate holds no network code. The store checks everything a fetcher sends.

use std::fmt;
use std::io::Read;

/// Fetches one URL as a byte stream. `expected_size` and `expected_sha256` are what the index
/// says the body is; a fetcher may use them (to refuse a `Content-Length` that's too large, to
/// look in a content-addressed cache) but needn't: the store stops reading past the size plus a
/// little slack, and refuses the bytes unless their SHA-256 matches.
///
/// An error from `fetch`, or from reading the stream, moves on to the next candidate URL (a
/// mirror) unless it is [`FetchError::fatal`].
pub trait Fetcher {
    fn fetch(
        &self,
        url: &str,
        expected_size: u64,
        expected_sha256: &str,
    ) -> Result<Box<dyn Read + '_>, FetchError>;
}

/// Why a fetch failed, for the person reading the error.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FetchError {
    message: String,
    fatal: bool,
}

impl FetchError {
    /// A failure of this URL: the store tries the next candidate.
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            fatal: false,
        }
    }

    /// A failure that should stop the install (the user cancelled, the app is shutting down):
    /// no other candidate is tried. Returned from a stream's `read`, wrap it in an `io::Error`
    /// (`io::Error::other(FetchError::fatal(..))`).
    pub fn fatal(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            fatal: true,
        }
    }

    pub fn is_fatal(&self) -> bool {
        self.fatal
    }

    pub fn message(&self) -> &str {
        &self.message
    }
}

impl fmt::Display for FetchError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for FetchError {}

/// A [`Fetcher`] for local copies of a release: a `file://` URL is read from disk (a plain local
/// directory given as a mirror is one, see [`crate::mirror_url`]); any other URL goes to
/// `network`, or fails (and the next candidate is tried) when there is none. The store checks the
/// bytes as it does any fetcher's.
#[derive(Clone, Copy, Default)]
pub struct FileFetcher<'a> {
    pub network: Option<&'a dyn Fetcher>,
}

impl Fetcher for FileFetcher<'_> {
    fn fetch(
        &self,
        url: &str,
        expected_size: u64,
        expected_sha256: &str,
    ) -> Result<Box<dyn Read + '_>, FetchError> {
        if let Some(path) = crate::url::file_path(url) {
            let file = std::fs::File::open(&path)
                .map_err(|e| FetchError::new(format!("{}: {e}", path.display())))?;
            return Ok(Box::new(file));
        }
        match self.network {
            Some(network) => network.fetch(url, expected_size, expected_sha256),
            None => Err(FetchError::new(format!(
                "{url}: only file:// URLs can be read here"
            ))),
        }
    }
}

/// Whether a read error carries a fatal `FetchError`.
pub(crate) fn is_fatal(e: &std::io::Error) -> bool {
    e.get_ref()
        .and_then(|inner| inner.downcast_ref::<FetchError>())
        .is_some_and(FetchError::is_fatal)
}
