//! Resolving a URL reference against a base (RFC 3986, section 5.2): an index's relative pack
//! URLs resolve against the index's own URL, and a mirror's against its base, so any static copy
//! of a release's directory, `file://` included, is a mirror. A mirror a person configures may
//! also be a plain local directory: [`location`] turns it into a `file://` URL. String work only:
//! nothing here opens a connection.

use std::path::{Path, PathBuf};

struct Parts<'a> {
    scheme: Option<&'a str>,
    authority: Option<&'a str>,
    path: &'a str,
    query: Option<&'a str>,
    fragment: Option<&'a str>,
}

fn split(s: &str) -> Parts<'_> {
    let (s, fragment) = match s.split_once('#') {
        Some((a, f)) => (a, Some(f)),
        None => (s, None),
    };
    let (s, query) = match s.split_once('?') {
        Some((a, q)) => (a, Some(q)),
        None => (s, None),
    };
    let (scheme, rest) = match s.find(':') {
        Some(i) if is_scheme(&s[..i]) => (Some(&s[..i]), &s[i + 1..]),
        _ => (None, s),
    };
    let (authority, path) = match rest.strip_prefix("//") {
        Some(r) => {
            let end = r.find('/').unwrap_or(r.len());
            (Some(&r[..end]), &r[end..])
        }
        None => (None, rest),
    };
    Parts {
        scheme,
        authority,
        path,
        query,
        fragment,
    }
}

fn is_scheme(s: &str) -> bool {
    let mut bytes = s.bytes();
    bytes.next().is_some_and(|b| b.is_ascii_alphabetic())
        && bytes.all(|b| b.is_ascii_alphanumeric() || matches!(b, b'+' | b'-' | b'.'))
}

/// RFC 3986, 5.2.4.
fn remove_dot_segments(path: &str) -> String {
    let mut out: Vec<&str> = Vec::new();
    let absolute = path.starts_with('/');
    let segments: Vec<&str> = path.split('/').collect();
    let last = segments.len() - 1;
    for (i, seg) in segments.iter().enumerate() {
        match *seg {
            "." => {
                if i == last {
                    out.push("");
                }
            }
            ".." => {
                if out.len() > usize::from(absolute) {
                    out.pop();
                }
                if i == last {
                    out.push("");
                }
            }
            s => out.push(s),
        }
    }
    let joined = out.join("/");
    if absolute && !joined.starts_with('/') {
        format!("/{joined}")
    } else {
        joined
    }
}

/// `reference` resolved against `base`: an absolute URL is kept as it is, a relative one replaces
/// the base's last path segment (`../` climbs).
pub fn resolve(base: &str, reference: &str) -> String {
    let r = split(reference);
    let b = split(base);
    let (scheme, authority, path, query);
    if r.scheme.is_some() {
        scheme = r.scheme;
        authority = r.authority;
        path = remove_dot_segments(r.path);
        query = r.query;
    } else {
        scheme = b.scheme;
        if r.authority.is_some() {
            authority = r.authority;
            path = remove_dot_segments(r.path);
            query = r.query;
        } else {
            authority = b.authority;
            if r.path.is_empty() {
                path = b.path.to_owned();
                query = r.query.or(b.query);
            } else {
                path = if r.path.starts_with('/') {
                    remove_dot_segments(r.path)
                } else {
                    let merged = if b.authority.is_some() && b.path.is_empty() {
                        format!("/{}", r.path)
                    } else {
                        let dir = b.path.rfind('/').map_or("", |i| &b.path[..=i]);
                        format!("{dir}{}", r.path)
                    };
                    remove_dot_segments(&merged)
                };
                query = r.query;
            }
        }
    }
    let mut out = String::new();
    if let Some(s) = scheme {
        out.push_str(s);
        out.push(':');
    }
    if let Some(a) = authority {
        out.push_str("//");
        out.push_str(a);
    }
    out.push_str(&path);
    if let Some(q) = query {
        out.push('?');
        out.push_str(q);
    }
    if let Some(f) = r.fragment {
        out.push('#');
        out.push_str(f);
    }
    out
}

/// A mirror's base URL as a directory, so a pack's relative URL lands inside it rather than
/// replacing its last segment. A mirror given as its index (`…/index.json`) is kept: relative
/// URLs resolve beside it.
pub(crate) fn as_directory(base: &str) -> String {
    let p = split(base);
    if p.path.ends_with('/') || p.path.ends_with(".json") || p.query.is_some() || p.fragment.is_some() {
        base.to_owned()
    } else {
        format!("{base}/")
    }
}

/// A mirror (or index) location as a URL: a URL (`https://`, `file://` ...) is kept as it is; a
/// local path (absolute, relative to the current directory, or a Windows drive path) becomes a
/// `file://` URL, so a plain directory holding a copy of a release is a mirror.
pub fn location(s: &str) -> String {
    if is_url(s) {
        return s.to_owned();
    }
    let path = Path::new(s);
    let absolute = if path.is_absolute() {
        path.to_path_buf()
    } else {
        std::env::current_dir().map_or_else(|_| path.to_path_buf(), |d| d.join(path))
    };
    let mut url = file_url(&absolute);
    if (s.ends_with('/') || s.ends_with('\\')) && !url.ends_with('/') {
        url.push('/');
    }
    url
}

/// Whether `s` is a URL rather than a path: it has a scheme, and not a one-letter one (`C:` is a
/// Windows drive).
fn is_url(s: &str) -> bool {
    split(s).scheme.is_some_and(|scheme| scheme.len() > 1)
}

/// `path` (absolute) as a `file://` URL, percent-encoding all but unreserved characters, `/` and
/// a drive's `:`.
fn file_url(path: &Path) -> String {
    let mut text = path.to_string_lossy().into_owned();
    if cfg!(windows) {
        text = text.replace('\\', "/");
    }
    if !text.starts_with('/') {
        text.insert(0, '/');
    }
    let mut out = String::from("file://");
    for b in text.bytes() {
        if b.is_ascii_alphanumeric() || matches!(b, b'-' | b'.' | b'_' | b'~' | b'/' | b':') {
            out.push(char::from(b));
        } else {
            out.push_str(&format!("%{b:02X}"));
        }
    }
    out
}

/// The local path a `file://` URL names (no host, or `localhost`), percent-decoded; `None` for
/// any other URL.
pub fn file_path(url: &str) -> Option<PathBuf> {
    let p = split(url);
    if !p.scheme?.eq_ignore_ascii_case("file") || !matches!(p.authority, None | Some("" | "localhost")) {
        return None;
    }
    let bytes = p.path.as_bytes();
    let mut raw = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        let hex = |b: u8| char::from(b).to_digit(16);
        if bytes[i] == b'%'
            && let (Some(hi), Some(lo)) = (
                bytes.get(i + 1).copied().and_then(hex),
                bytes.get(i + 2).copied().and_then(hex),
            )
        {
            raw.push(u8::try_from(hi * 16 + lo).ok()?);
            i += 3;
        } else {
            raw.push(bytes[i]);
            i += 1;
        }
    }
    let mut text = String::from_utf8(raw).ok()?;
    // file:///C:/x is C:/x on Windows
    let drive = text.as_bytes();
    if cfg!(windows)
        && drive.len() >= 3
        && drive[0] == b'/'
        && drive[1].is_ascii_alphabetic()
        && drive[2] == b':'
    {
        text.remove(0);
    }
    Some(PathBuf::from(text))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rfc3986_examples() {
        let base = "http://a/b/c/d;p?q";
        for (r, want) in [
            ("g:h", "g:h"),
            ("g", "http://a/b/c/g"),
            ("./g", "http://a/b/c/g"),
            ("g/", "http://a/b/c/g/"),
            ("/g", "http://a/g"),
            ("//g", "http://g"),
            ("?y", "http://a/b/c/d;p?y"),
            ("g?y", "http://a/b/c/g?y"),
            ("#s", "http://a/b/c/d;p?q#s"),
            ("g#s", "http://a/b/c/g#s"),
            ("", "http://a/b/c/d;p?q"),
            (".", "http://a/b/c/"),
            ("./", "http://a/b/c/"),
            ("..", "http://a/b/"),
            ("../", "http://a/b/"),
            ("../g", "http://a/b/g"),
            ("../..", "http://a/"),
            ("../../g", "http://a/g"),
            ("../../../g", "http://a/g"),
            ("/./g", "http://a/g"),
            ("/../g", "http://a/g"),
            ("g.", "http://a/b/c/g."),
            ("..g", "http://a/b/c/..g"),
            ("./../g", "http://a/b/g"),
            ("g/./h", "http://a/b/c/g/h"),
            ("g/../h", "http://a/b/c/h"),
        ] {
            assert_eq!(resolve(base, r), want, "{r}");
        }
    }

    #[test]
    fn files_and_mirrors() {
        let index = "file:///tmp/release/index.json";
        assert_eq!(
            resolve(index, "world-2026.11.tar.xz"),
            "file:///tmp/release/world-2026.11.tar.xz"
        );
        assert_eq!(resolve(index, "../files/w.tar.xz"), "file:///tmp/files/w.tar.xz");
        assert_eq!(
            resolve("file:///C:/Users/me/index.json", "w.tar.xz"),
            "file:///C:/Users/me/w.tar.xz"
        );
        assert_eq!(resolve(index, "https://h/x.tar.xz"), "https://h/x.tar.xz");
        assert_eq!(
            as_directory("https://m.example/2026.11"),
            "https://m.example/2026.11/"
        );
        assert_eq!(
            as_directory("https://m.example/2026.11/"),
            "https://m.example/2026.11/"
        );
        assert_eq!(
            resolve(&as_directory("https://m.example"), "w.tar.xz"),
            "https://m.example/w.tar.xz"
        );
    }

    #[test]
    fn local_directories_are_file_urls() {
        assert_eq!(location("https://m.example/r/"), "https://m.example/r/");
        assert_eq!(location("file:///srv/r"), "file:///srv/r");
        if cfg!(unix) {
            assert_eq!(location("/srv/a copy/r"), "file:///srv/a%20copy/r");
            assert_eq!(location("/srv/r/"), "file:///srv/r/");
            let here = std::env::current_dir().unwrap();
            assert_eq!(file_path(&location("rel/dir")).unwrap(), here.join("rel/dir"));
            assert_eq!(
                file_path("file:///srv/a%20copy/w.pw").unwrap(),
                PathBuf::from("/srv/a copy/w.pw")
            );
        }
        assert_eq!(file_path("https://m.example/w.pw"), None);
        assert_eq!(file_path("file://elsewhere/w.pw"), None);
    }
}
