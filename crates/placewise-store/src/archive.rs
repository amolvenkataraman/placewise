//! Unpacking a pack archive (`<name>-<version>.tar.xz`) safely.
//!
//! The archive is untrusted until every file matches `pack.json`, so nothing here hands control to
//! a generic extractor: each entry is checked and then written by hand, regular files and
//! directories only, always below the destination, and never over another entry.

use std::collections::BTreeSet;
use std::fs;
use std::io::{self, BufReader, Read};
use std::path::Path;

use lzma_rust2::XzReader;
use tar::EntryType;

use crate::Error;
use crate::consts::{MAX_ARCHIVE_MEMBERS, MAX_UNPACK_RATIO, MIN_UNPACK_LIMIT_BYTES};

/// The path's components if it's a plain relative path that stays put, else `None`.
///
/// Refuses absolute paths, `..`, backslashes (a Windows separator that POSIX treats as a
/// character), colons (drive letters and NTFS streams) and NUL, so the same archive is safe on
/// every OS.
pub fn safe_parts(path: &str) -> Option<Vec<&str>> {
    if path.is_empty() || path.starts_with('/') || path.contains(['\\', ':', '\0']) {
        return None;
    }
    let parts: Vec<&str> = path.split('/').filter(|p| !p.is_empty() && *p != ".").collect();
    if parts.is_empty() || parts.contains(&"..") {
        return None;
    }
    Some(parts)
}

/// The most an archive of `archive_size` bytes may unpack to.
pub(crate) fn unpack_limit(archive_size: u64) -> u64 {
    MIN_UNPACK_LIMIT_BYTES.max(MAX_UNPACK_RATIO.saturating_mul(archive_size))
}

/// Unpack the tar.xz `archive` into `dest`. Every entry must sit under `top/`.
pub(crate) fn safe_extract(archive: &Path, dest: &Path, top: &str, max_bytes: u64) -> Result<(), Error> {
    let file = fs::File::open(archive).map_err(|e| Error::io(archive.display(), e))?;
    let xz = XzReader::new(BufReader::new(file), true);
    let mut tar = tar::Archive::new(xz);
    let entries = tar.entries().map_err(not_tar_xz)?;
    let mut seen = BTreeSet::new();
    let (mut total, mut count) = (0u64, 0usize);
    for entry in entries {
        let mut entry = entry.map_err(not_tar_xz)?;
        let kind = entry.header().entry_type();
        if kind == EntryType::XGlobalHeader {
            continue; // archive-wide PAX defaults: no file of its own
        }
        let raw = entry.path_bytes();
        let name = String::from_utf8_lossy(&raw).into_owned();
        count += 1;
        if count > MAX_ARCHIVE_MEMBERS {
            return Err(Error::Integrity(format!(
                "archive has more than {MAX_ARCHIVE_MEMBERS} entries"
            )));
        }
        let parts = std::str::from_utf8(&raw)
            .ok()
            .and_then(safe_parts)
            .ok_or_else(|| Error::Integrity(format!("archive entry '{name}' has an unsafe path")))?;
        if parts[0] != top {
            return Err(Error::Integrity(format!(
                "archive entry '{name}' is outside {top}/"
            )));
        }
        if matches!(kind, EntryType::Symlink | EntryType::Link) {
            return Err(Error::Integrity(format!(
                "archive entry '{name}' is a link; packs hold only files and directories"
            )));
        }
        let target = parts.iter().fold(dest.to_path_buf(), |p, part| p.join(part));
        let clash = || Error::Integrity(format!("archive entry '{name}' clashes with another entry"));
        if kind == EntryType::Directory {
            match fs::create_dir_all(&target) {
                Ok(()) => continue,
                Err(e) if is_clash(&e) || target.is_file() => return Err(clash()),
                Err(e) => return Err(Error::io(target.display(), e)),
            }
        }
        if !matches!(kind, EntryType::Regular | EntryType::Continuous) {
            return Err(Error::Integrity(format!(
                "archive entry '{name}' is a device or special file"
            )));
        }
        if !seen.insert(parts.join("/")) {
            return Err(Error::Integrity(format!(
                "archive has a duplicate entry '{name}'"
            )));
        }
        let size = entry.size();
        total = total.saturating_add(size);
        if total > max_bytes {
            return Err(Error::Integrity(format!(
                "archive unpacks to more than {max_bytes} bytes"
            )));
        }
        if let Some(parent) = target.parent() {
            match fs::create_dir_all(parent) {
                Ok(()) => {}
                Err(e) if is_clash(&e) || parent.is_file() => return Err(clash()),
                Err(e) => return Err(Error::io(parent.display(), e)),
            }
        }
        let mut out = match fs::OpenOptions::new().write(true).create_new(true).open(&target) {
            Ok(f) => f,
            Err(e) if is_clash(&e) || target.exists() => return Err(clash()),
            Err(e) => return Err(Error::io(target.display(), e)),
        };
        let copied = io::copy(&mut (&mut entry).take(size), &mut out).map_err(not_tar_xz)?;
        if copied != size {
            return Err(not_tar_xz(io::Error::from(io::ErrorKind::UnexpectedEof)));
        }
    }
    Ok(())
}

fn is_clash(e: &io::Error) -> bool {
    matches!(
        e.kind(),
        io::ErrorKind::AlreadyExists | io::ErrorKind::NotADirectory | io::ErrorKind::IsADirectory
    )
}

fn not_tar_xz(e: io::Error) -> Error {
    Error::Integrity(format!("not a valid tar.xz archive ({e})"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn safe_and_unsafe_paths() {
        assert_eq!(safe_parts("a/./b//c"), Some(vec!["a", "b", "c"]));
        for bad in ["", "/a", "a/../b", "..", "C:/x", "a\\b", "a\0b", ".", "./"] {
            assert_eq!(safe_parts(bad), None, "{bad:?}");
        }
    }
}
