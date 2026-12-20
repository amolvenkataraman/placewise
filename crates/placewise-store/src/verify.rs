//! Checking a pack directory against its `pack.json`: the files on disk must be exactly the ones
//! it lists, byte for byte. Installing runs it on the unpacked archive before the directory moves
//! into place; `verify` runs it on installed packs.

use std::collections::BTreeMap;
use std::fs;
use std::io::{self, Read};
use std::path::{Path, PathBuf};

use serde_json::{Map, Value};
use sha2::{Digest, Sha256};

use crate::archive::safe_parts;
use crate::consts::{CHUNK_BYTES, DIR_SCHEMAS, HASH_THREADS, PACK_MANIFEST};

/// Problems with the pack directory `root`, one line each; empty if it's intact. `pack.json` must
/// name pack `name` at `version` (`expected_from` says who claims so, for the message) and a
/// schema this store reads. An error reading a listed file is returned as an error (the first in
/// file order), not a problem.
pub fn check_pack_dir(
    root: &Path,
    name: &str,
    version: &str,
    expected_from: &str,
) -> io::Result<Vec<String>> {
    let manifest_path = root.join(PACK_MANIFEST);
    match fs::symlink_metadata(&manifest_path) {
        Ok(m) if m.is_file() => {}
        _ => return Ok(vec![format!("{PACK_MANIFEST} is missing")]),
    }
    let manifest: Map<String, Value> = match fs::read(&manifest_path)
        .map_err(|e| e.to_string())
        .and_then(|b| serde_json::from_slice::<Value>(&b).map_err(|e| e.to_string()))
    {
        Ok(Value::Object(m)) => m,
        Ok(_) => return Ok(vec![format!("{PACK_MANIFEST} is not a JSON object")]),
        Err(e) => return Ok(vec![format!("{PACK_MANIFEST} is unreadable ({e})")]),
    };
    let schema = manifest.get("schema");
    if !schema
        .and_then(Value::as_u64)
        .is_some_and(|s| DIR_SCHEMAS.contains(&s))
    {
        // a different schema may lay files out differently, so nothing else can be judged
        return Ok(vec![format!(
            "{PACK_MANIFEST} has schema {}; a pack directory has schema {DIR_SCHEMAS:?}",
            py_repr(schema)
        )]);
    }
    let mut problems = Vec::new();
    let said = (manifest.get("name"), manifest.get("version"));
    if said.0.and_then(Value::as_str) != Some(name) || said.1.and_then(Value::as_str) != Some(version) {
        problems.push(format!(
            "{PACK_MANIFEST} says {} {}, but {expected_from} says {name} {version}",
            py_str(said.0),
            py_str(said.1)
        ));
    }
    let (listed, bad) = listed_files(manifest.get("files"));
    problems.extend(bad);
    let (present, odd) = files_on_disk(root)?;
    problems.extend(odd);
    let jobs: Vec<(&String, &PathBuf, &(String, i64))> = listed
        .iter()
        .filter_map(|(rel, meta)| present.get(rel).map(|p| (rel, p, meta)))
        .collect();
    let mut found = file_problems(&jobs)?.into_iter();
    for rel in listed.keys() {
        let problem = if present.contains_key(rel) {
            found.next().flatten()
        } else {
            Some(format!("listed in {PACK_MANIFEST} but missing"))
        };
        if let Some(p) = problem {
            problems.push(format!("{rel}: {p}"));
        }
    }
    for rel in present.keys() {
        if !listed.contains_key(rel) && rel != PACK_MANIFEST {
            problems.push(format!("{rel}: not listed in {PACK_MANIFEST}"));
        }
    }
    Ok(problems)
}

/// A JSON value as Python's repr would print it, so messages read as they always have.
fn py_repr(v: Option<&Value>) -> String {
    match v {
        None | Some(Value::Null) => "None".into(),
        Some(Value::Bool(b)) => (if *b { "True" } else { "False" }).into(),
        Some(Value::String(s)) => format!("'{s}'"),
        Some(other) => other.to_string(),
    }
}

fn py_str(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        other => py_repr(other),
    }
}

/// `{relative path: (sha256, size)}` of the files `pack.json` lists, plus problems with entries.
fn listed_files(files: Option<&Value>) -> (BTreeMap<String, (String, i64)>, Vec<String>) {
    let Some(Value::Object(files)) = files else {
        return (
            BTreeMap::new(),
            vec![format!("{PACK_MANIFEST} has no files table")],
        );
    };
    let mut listed = BTreeMap::new();
    let mut problems = Vec::new();
    for (rel, meta) in files.iter().collect::<BTreeMap<_, _>>() {
        let Some(parts) = safe_parts(rel) else {
            problems.push(format!("{PACK_MANIFEST} lists an unsafe path '{rel}'"));
            continue;
        };
        let sha = meta.get("sha256").and_then(Value::as_str);
        let size = meta.get("size").and_then(Value::as_i64);
        let (Some(sha), Some(size)) = (sha, size) else {
            problems.push(format!("{rel}: {PACK_MANIFEST} entry needs a sha256 and a size"));
            continue;
        };
        listed.insert(parts.join("/"), (sha.to_ascii_lowercase(), size));
    }
    (listed, problems)
}

/// `{relative path: path}` of the regular files under `root`, plus a problem for anything that
/// is neither a file nor a directory (links are never followed).
fn files_on_disk(root: &Path) -> io::Result<(BTreeMap<String, PathBuf>, Vec<String>)> {
    let mut present = BTreeMap::new();
    let mut problems = Vec::new();
    let mut stack = vec![(root.to_path_buf(), String::new())];
    while let Some((dir, prefix)) = stack.pop() {
        for entry in fs::read_dir(&dir)? {
            let entry = entry?;
            let name = entry.file_name().to_string_lossy().into_owned();
            let rel = if prefix.is_empty() {
                name
            } else {
                format!("{prefix}/{name}")
            };
            let kind = entry.file_type()?;
            if kind.is_dir() {
                stack.push((entry.path(), rel));
            } else if kind.is_file() {
                present.insert(rel, entry.path());
            } else {
                problems.push(format!("{rel}: a link or special file, not a regular file"));
            }
        }
    }
    problems.sort();
    Ok((present, problems))
}

pub(crate) fn sha256_file(path: &Path) -> io::Result<String> {
    let mut f = fs::File::open(path)?;
    let mut digest = Sha256::new();
    let mut buf = vec![0u8; CHUNK_BYTES];
    loop {
        let n = f.read(&mut buf)?;
        if n == 0 {
            break;
        }
        digest.update(&buf[..n]);
    }
    Ok(hex(&digest.finalize()))
}

pub(crate) fn hex(bytes: &[u8]) -> String {
    use std::fmt::Write;
    bytes.iter().fold(String::with_capacity(64), |mut s, b| {
        let _ = write!(s, "{b:02x}");
        s
    })
}

/// A problem with one listed file that is present, or `None`: the size first, then the hash.
fn file_problem(path: &Path, (sha, size): &(String, i64)) -> io::Result<Option<String>> {
    let actual = fs::metadata(path)?.len();
    if i64::try_from(actual).ok() != Some(*size) {
        return Ok(Some(format!("{actual} bytes, {PACK_MANIFEST} says {size}")));
    }
    if &sha256_file(path)? != sha {
        return Ok(Some(format!("sha256 doesn't match {PACK_MANIFEST}")));
    }
    Ok(None)
}

type Job<'a> = (&'a String, &'a PathBuf, &'a (String, i64));

/// `file_problem` for each job, in order; several files are hashed at once where threads exist.
/// An error reading one is returned once, the first in order, as a plain loop would.
fn file_problems(jobs: &[Job<'_>]) -> io::Result<Vec<Option<String>>> {
    let workers = std::thread::available_parallelism()
        .map_or(1, usize::from)
        .min(HASH_THREADS)
        .min(jobs.len());
    if workers <= 1 {
        return jobs.iter().map(|(_, p, m)| file_problem(p, m)).collect();
    }
    let next = std::sync::atomic::AtomicUsize::new(0);
    let mut results: Vec<Option<io::Result<Option<String>>>> = (0..jobs.len()).map(|_| None).collect();
    let done: Vec<Vec<(usize, io::Result<Option<String>>)>> = std::thread::scope(|s| {
        let handles: Vec<_> = (0..workers)
            .map(|_| {
                s.spawn(|| {
                    let mut out = Vec::new();
                    loop {
                        let i = next.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                        let Some((_, path, meta)) = jobs.get(i) else {
                            break out;
                        };
                        out.push((i, file_problem(path, meta)));
                    }
                })
            })
            .collect();
        handles
            .into_iter()
            .map(|h| h.join().unwrap_or_default())
            .collect()
    });
    for (i, r) in done.into_iter().flatten() {
        results[i] = Some(r);
    }
    results
        .into_iter()
        .map(|r| r.unwrap_or_else(|| Err(io::Error::other("a hashing thread panicked"))))
        .collect()
}
