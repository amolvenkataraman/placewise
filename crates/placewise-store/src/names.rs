//! Pack names and versions. Both become directory names, so they are restricted to what's safe
//! on every platform; a path built from validated ones can never leave `packs/`.

use crate::Error;

fn is_name(name: &str) -> bool {
    let mut bytes = name.bytes();
    matches!(bytes.next(), Some(b'a'..=b'z' | b'0'..=b'9'))
        && bytes.all(|b| matches!(b, b'a'..=b'z' | b'0'..=b'9' | b'-'))
}

fn is_version(version: &str) -> bool {
    let digits = |s: &str, n: Option<usize>| {
        !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit()) && n.is_none_or(|n| s.len() == n)
    };
    let parts: Vec<&str> = version.split('.').collect();
    match parts.as_slice() {
        [y, m] => digits(y, Some(4)) && digits(m, Some(2)),
        [y, m, n] => digits(y, Some(4)) && digits(m, Some(2)) && digits(n, None),
        _ => false,
    }
}

/// `name` if it's a valid pack name: lowercase letters, digits and hyphens, not starting with a
/// hyphen.
pub fn check_name(name: &str) -> Result<&str, Error> {
    if is_name(name) {
        Ok(name)
    } else {
        Err(Error::Invalid(format!(
            "invalid pack name '{name}': lowercase letters, digits and hyphens only"
        )))
    }
}

/// `version` if it's a valid pack version: CalVer `YYYY.MM`, with an optional `.N` re-release.
pub fn check_version(version: &str) -> Result<&str, Error> {
    if is_version(version) {
        Ok(version)
    } else {
        Err(Error::Invalid(format!(
            "invalid pack version '{version}': expected YYYY.MM or YYYY.MM.N"
        )))
    }
}

/// Sort key: "2026.10.10" is newer than "2026.10.2", which plain string order gets wrong. Call it
/// on validated versions; anything else sorts first.
pub fn version_key(version: &str) -> Vec<u64> {
    version.split('.').map(|p| p.parse().unwrap_or(0)).collect()
}

/// `("us-nature", "2026.11")` for `"us-nature-2026.11"`; `None` for anything that isn't a pack
/// directory's name. The name is the shortest that leaves a version after its hyphen.
pub fn parse_pack_dir(dirname: &str) -> Option<(&str, &str)> {
    dirname
        .match_indices('-')
        .map(|(i, _)| (&dirname[..i], &dirname[i + 1..]))
        .find(|(name, version)| is_name(name) && is_version(version))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_and_versions() {
        for ok in ["world", "usa-zip", "0a", "a-"] {
            assert!(check_name(ok).is_ok(), "{ok}");
        }
        for bad in ["", "-a", "World", "a_b", "../x", "a/b", "ä"] {
            assert!(check_name(bad).is_err(), "{bad}");
        }
        for ok in ["2026.11", "2026.11.1", "2026.11.10"] {
            assert!(check_version(ok).is_ok(), "{ok}");
        }
        for bad in [
            "",
            "2026",
            "26.11",
            "2026.1",
            "2026.11.",
            "../11",
            "2026.11.x",
            "2026.11.1.1",
        ] {
            assert!(check_version(bad).is_err(), "{bad}");
        }
        assert!(version_key("2026.10.10") > version_key("2026.10.2"));
        assert!(version_key("2026.10.1") > version_key("2026.10"));
    }

    #[test]
    fn pack_dirs() {
        assert_eq!(
            parse_pack_dir("us-nature-2026.11"),
            Some(("us-nature", "2026.11"))
        );
        assert_eq!(parse_pack_dir("world-2026.11.2"), Some(("world", "2026.11.2")));
        assert_eq!(parse_pack_dir(".tmp-abc"), None);
        assert_eq!(parse_pack_dir("world"), None);
        assert_eq!(parse_pack_dir("not-a-pack"), None);
    }
}
