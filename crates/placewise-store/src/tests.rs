//! The store end to end over in-memory fetchers: installs, the integrity checks that keep a bad
//! stream from leaving anything behind, mirror fallback, requires, pruning, the lock and planning.

use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::{self, Read};
use std::path::{Path, PathBuf};
use std::time::Duration;

use lzma_rust2::{XzOptions, XzWriter};
use sha2::{Digest, Sha256};

use crate::resolve::{Want, plan, with_requires};
use crate::verify::hex;
use crate::{DirLock, Error, FetchError, Fetcher, FileFetcher, Index, InstallOptions, LockOptions, Store};

fn sha(data: &[u8]) -> String {
    hex(&Sha256::digest(data))
}

fn scratch(tag: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "placewise-store-{tag}-{}-{}",
        std::process::id(),
        crate::fsx::random_hex()
    ));
    fs::create_dir_all(&dir).unwrap();
    dir
}

/// A tar entry: (path written raw into the header, type, bytes).
type Item = (String, tar::EntryType, Vec<u8>);

fn file(path: &str, data: &[u8]) -> Item {
    (path.to_owned(), tar::EntryType::Regular, data.to_vec())
}

fn tar_xz(items: &[Item]) -> Vec<u8> {
    let mut b = tar::Builder::new(Vec::new());
    for (path, kind, data) in items {
        let mut h = tar::Header::new_ustar();
        h.set_entry_type(*kind);
        h.set_mode(0o644);
        h.set_size(data.len() as u64);
        // written raw, so the tests can build the archives a safe writer would refuse to
        let name = &mut h.as_ustar_mut().unwrap().name;
        name[..path.len()].copy_from_slice(path.as_bytes());
        if *kind == tar::EntryType::Symlink {
            h.set_link_name_literal("/etc/passwd").unwrap();
        }
        h.set_cksum();
        b.append(&h, data.as_slice()).unwrap();
    }
    let tar = b.into_inner().unwrap();
    let mut xz = XzWriter::new(Vec::new(), XzOptions::with_preset(1)).unwrap();
    io::Write::write_all(&mut xz, &tar).unwrap();
    xz.finish().unwrap()
}

fn manifest(name: &str, version: &str, files: &[(&str, &[u8])]) -> Vec<u8> {
    let listed: serde_json::Map<String, serde_json::Value> = files
        .iter()
        .map(|(p, d)| {
            (
                (*p).to_owned(),
                serde_json::json!({"sha256": sha(d), "size": d.len()}),
            )
        })
        .collect();
    serde_json::to_vec(&serde_json::json!({"schema": 2, "name": name, "version": version, "files": listed}))
        .unwrap()
}

fn pack_items(name: &str, version: &str) -> Vec<Item> {
    let top = format!("{name}-{version}");
    let files: [(&str, &[u8]); 2] = [
        ("countries/layer.json", br#"{"name": "countries"}"#),
        ("countries/col/id.npy", b"\x93NUMPY column bytes"),
    ];
    let mut items = vec![(top.clone(), tar::EntryType::Directory, Vec::new())];
    items.push(file(
        &format!("{top}/pack.json"),
        &manifest(name, version, &files),
    ));
    items.extend(files.iter().map(|(p, d)| file(&format!("{top}/{p}"), d)));
    items
}

/// A release held in memory: URL → bytes, and the index describing it.
struct Release {
    files: BTreeMap<String, Vec<u8>>,
    packs: serde_json::Map<String, serde_json::Value>,
    mirrors: Vec<String>,
}

const BASE: &str = "https://example.invalid/release/";

impl Release {
    fn new() -> Self {
        Self {
            files: BTreeMap::new(),
            packs: serde_json::Map::new(),
            mirrors: Vec::new(),
        }
    }

    fn add(&mut self, name: &str, version: &str, archive: Vec<u8>, extra: serde_json::Value) -> &mut Self {
        let file = format!("{name}-{version}.tar.xz");
        let mut entry = serde_json::json!({"version": version, "schema": 2, "url": file,
            "sha256": sha(&archive), "size_bytes": archive.len(), "sources": ["test"]});
        if let (Some(e), Some(x)) = (entry.as_object_mut(), extra.as_object()) {
            e.extend(x.clone());
        }
        self.packs.insert(name.into(), entry);
        self.files.insert(format!("{BASE}{file}"), archive);
        self
    }

    fn pack(&mut self, name: &str, version: &str) -> &mut Self {
        self.add(
            name,
            version,
            tar_xz(&pack_items(name, version)),
            serde_json::json!({}),
        )
    }

    fn index(&self) -> Index {
        let doc = serde_json::json!({"schema": 1, "packs": self.packs, "mirrors": self.mirrors});
        Index::parse(&serde_json::to_vec(&doc).unwrap(), &format!("{BASE}index.json")).unwrap()
    }
}

/// Serves a map of URL → bytes, mangled per URL as a test asks; records what was asked for.
#[derive(Default)]
struct MemoryFetcher {
    files: BTreeMap<String, Vec<u8>>,
    mangle: BTreeMap<String, Mangle>,
    asked: RefCell<Vec<String>>,
}

#[derive(Clone, Copy)]
enum Mangle {
    Corrupt,
    Truncate,
    Refuse,
    FailMidway,
    Abort,
}

impl Fetcher for MemoryFetcher {
    fn fetch(&self, url: &str, _size: u64, _sha: &str) -> Result<Box<dyn Read + '_>, FetchError> {
        self.asked.borrow_mut().push(url.to_owned());
        let mut data = self
            .files
            .get(url)
            .cloned()
            .ok_or_else(|| FetchError::new("HTTP 404 Not Found"))?;
        match self.mangle.get(url) {
            None => {}
            Some(Mangle::Corrupt) => {
                let mid = data.len() / 2;
                data[mid] ^= 0x55;
            }
            Some(Mangle::Truncate) => data.truncate(data.len() / 2),
            Some(Mangle::Refuse) => return Err(FetchError::new("connection refused")),
            Some(Mangle::FailMidway) => {
                data.truncate(data.len() / 2);
                return Ok(Box::new(
                    io::Cursor::new(data).chain(Failing(FetchError::new("connection reset"))),
                ));
            }
            Some(Mangle::Abort) => {
                return Ok(Box::new(
                    io::Cursor::new(data).chain(Failing(FetchError::fatal("cancelled"))),
                ));
            }
        }
        Ok(Box::new(io::Cursor::new(data)))
    }
}

struct Failing(FetchError);

impl Read for Failing {
    fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
        Err(io::Error::other(self.0.clone()))
    }
}

fn fetcher(release: &Release) -> MemoryFetcher {
    MemoryFetcher {
        files: release.files.clone(),
        ..MemoryFetcher::default()
    }
}

/// Anything in packs/ that isn't a finished pack.
fn leftovers(store: &Store) -> Vec<String> {
    fs::read_dir(store.layout.packs())
        .map(|d| {
            d.flatten()
                .map(|e| e.file_name().to_string_lossy().into_owned())
                .filter(|n| n.starts_with('.'))
                .collect()
        })
        .unwrap_or_default()
}

fn assert_nothing_installed(store: &Store) {
    assert_eq!(store.installed().unwrap(), BTreeMap::new());
    assert_eq!(leftovers(store), Vec::<String>::new());
}

fn install(store: &Store, index: &Index, name: &str, f: &MemoryFetcher) -> Result<PathBuf, Error> {
    store.install(index, name, None, f, &mut InstallOptions::default())
}

#[test]
fn installs_a_pack_from_an_in_memory_fetcher() {
    let root = scratch("install");
    let mut release = Release::new();
    release.pack("world", "2026.11");
    let (store, index, f) = (Store::new(&root), release.index(), fetcher(&release));
    let mut calls = Vec::new();
    let mut progress = |done, total| calls.push((done, total));
    let path = store
        .install(
            &index,
            "world",
            None,
            &f,
            &mut InstallOptions {
                progress: Some(&mut progress),
                ..Default::default()
            },
        )
        .unwrap();
    assert_eq!(path, root.join("packs").join("world-2026.11"));
    assert!(path.join("countries/col/id.npy").is_file());
    assert_eq!(store.verify(None).unwrap(), Vec::<String>::new());
    assert_eq!(leftovers(&store), Vec::<String>::new());
    let size = release.files.values().next().unwrap().len() as u64;
    assert_eq!(calls.first(), Some(&(0, size)));
    assert_eq!(calls.last(), Some(&(size, size)));
    // installed and intact: no second download
    let again = MemoryFetcher::default();
    assert_eq!(install(&store, &index, "world", &again).unwrap(), path);
    assert!(again.asked.borrow().is_empty());
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn a_corrupted_or_truncated_stream_installs_nothing() {
    for mangle in [Mangle::Corrupt, Mangle::Truncate, Mangle::FailMidway] {
        let root = scratch("bad-stream");
        let mut release = Release::new();
        release.pack("world", "2026.11");
        let mut f = fetcher(&release);
        f.mangle.insert(format!("{BASE}world-2026.11.tar.xz"), mangle);
        let store = Store::new(&root);
        let err = install(&store, &release.index(), "world", &f).unwrap_err();
        match mangle {
            Mangle::FailMidway => assert!(
                matches!(err, Error::Download(ref m) if m.contains("reset")),
                "{err}"
            ),
            _ => assert!(
                matches!(err, Error::Integrity(ref m) if m.contains("sha256")),
                "{err}"
            ),
        }
        assert_nothing_installed(&store);
        fs::remove_dir_all(root).unwrap();
    }
}

#[test]
fn a_bad_mirror_is_passed_over_for_the_next() {
    let root = scratch("mirrors");
    let mut release = Release::new();
    release.pack("world", "2026.11");
    release.mirrors = vec![
        "https://mirror-a.invalid/r".into(),
        "https://mirror-b.invalid/r/".into(),
    ];
    let index = release.index();
    // the caller's mirrors first, then the index's URL, then the index's mirrors (#18)
    let extra = vec![
        "file:///srv/copy/".to_owned(),
        "https://cache.invalid/r/index.json".to_owned(),
        format!("{BASE}index.json"),
    ];
    assert_eq!(
        index.candidates("world", &extra),
        [
            "file:///srv/copy/world-2026.11.tar.xz".into(),
            "https://cache.invalid/r/world-2026.11.tar.xz".into(),
            format!("{BASE}world-2026.11.tar.xz"),
            "https://mirror-a.invalid/r/world-2026.11.tar.xz".into(),
            "https://mirror-b.invalid/r/world-2026.11.tar.xz".into(),
        ]
    );
    let good = release.files.values().next().unwrap().clone();
    let mut f = MemoryFetcher::default();
    f.files
        .insert(format!("{BASE}world-2026.11.tar.xz"), good.clone());
    f.mangle
        .insert(format!("{BASE}world-2026.11.tar.xz"), Mangle::Corrupt);
    f.files.insert(
        "https://mirror-a.invalid/r/world-2026.11.tar.xz".into(),
        good.clone(),
    );
    f.mangle.insert(
        "https://mirror-a.invalid/r/world-2026.11.tar.xz".into(),
        Mangle::Refuse,
    );
    f.files
        .insert("https://mirror-b.invalid/r/world-2026.11.tar.xz".into(), good);
    let store = Store::new(&root);
    assert!(install(&store, &index, "world", &f).unwrap().is_dir());
    assert_eq!(f.asked.borrow().len(), 3);
    assert_eq!(leftovers(&store), Vec::<String>::new());
    fs::remove_dir_all(root).unwrap();
}

/// A static copy of the release's files in a local directory: a mirror (#18).
fn copy_to(release: &Release, dir: &Path) {
    fs::create_dir_all(dir).unwrap();
    for (url, data) in &release.files {
        fs::write(dir.join(url.strip_prefix(BASE).unwrap()), data).unwrap();
    }
}

fn corrupt(path: &Path) {
    let mut data = fs::read(path).unwrap();
    let mid = data.len() / 2;
    data[mid] ^= 0x55;
    fs::write(path, data).unwrap();
}

#[test]
fn local_mirrors_serve_when_the_primary_fails_and_a_corrupt_copy_is_passed_over() {
    let root = scratch("local-mirrors");
    let mut release = Release::new();
    release.pack("world", "2026.11");
    let (a, b) = (root.join("copy a"), root.join("copy-b"));
    copy_to(&release, &a);
    copy_to(&release, &b);
    corrupt(&a.join("world-2026.11.tar.xz"));
    // the primary (BASE) is unreachable: the network fetcher has nothing and answers 404
    let network = MemoryFetcher::default();
    let files = FileFetcher {
        network: Some(&network),
    };
    let store = Store::new(root.join("data"));
    let mut options = InstallOptions {
        // a file:// URL and a plain directory
        extra_mirrors: vec![
            crate::mirror_url(&a.display().to_string()),
            b.display().to_string(),
        ],
        ..InstallOptions::default()
    };
    let index = release.index();
    let path = store
        .install(&index, "world", None, &files, &mut options)
        .unwrap();
    assert!(path.is_dir());
    assert!(store.verify(Some("world")).unwrap().is_empty());
    // the corrupt copy was read and refused before the good one; the primary was never asked
    assert!(network.asked.borrow().is_empty());
    assert_eq!(leftovers(&store), Vec::<String>::new());

    // every copy bad and the primary down: refused, naming each place tried
    corrupt(&b.join("world-2026.11.tar.xz"));
    let store = Store::new(root.join("data2"));
    let err = store
        .install(&index, "world", None, &files, &mut options)
        .unwrap_err();
    let msg = err.to_string();
    assert!(matches!(err, Error::Download(_)), "{msg}");
    assert!(msg.contains("none of 3 locations"), "{msg}");
    assert!(msg.contains("copy%20a/world-2026.11.tar.xz"), "{msg}");
    assert!(msg.contains("copy-b/world-2026.11.tar.xz"), "{msg}");
    assert!(msg.contains(BASE) && msg.contains("404"), "{msg}");
    assert!(msg.contains("sha256"), "{msg}");
    assert_nothing_installed(&store);
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn every_candidate_failing_names_each_and_a_fatal_error_stops_at_once() {
    let root = scratch("all-fail");
    let mut release = Release::new();
    release.pack("world", "2026.11");
    release.mirrors = vec!["https://mirror.invalid/".into()];
    let store = Store::new(&root);
    let err = install(&store, &release.index(), "world", &MemoryFetcher::default()).unwrap_err();
    let msg = err.to_string();
    assert!(matches!(err, Error::Download(_)), "{msg}");
    assert!(
        msg.contains(BASE) && msg.contains("mirror.invalid") && msg.contains("404"),
        "{msg}"
    );

    let mut f = fetcher(&release);
    f.mangle
        .insert(format!("{BASE}world-2026.11.tar.xz"), Mangle::Abort);
    let err = install(&store, &release.index(), "world", &f).unwrap_err();
    assert!(
        matches!(err, Error::Aborted(ref m) if m.contains("cancelled")),
        "{err}"
    );
    assert_eq!(f.asked.borrow().len(), 1);
    assert_nothing_installed(&store);
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn a_stream_longer_than_the_index_says_is_cut_off() {
    let root = scratch("too-long");
    let mut release = Release::new();
    release.pack("world", "2026.11");
    let url = format!("{BASE}world-2026.11.tar.xz");
    let mut f = fetcher(&release);
    f.files.get_mut(&url).unwrap().extend(vec![0u8; 200 * 1024]);
    let store = Store::new(&root);
    let err = install(&store, &release.index(), "world", &f).unwrap_err();
    assert!(
        matches!(err, Error::Download(ref m) if m.contains("larger")),
        "{err}"
    );
    assert_nothing_installed(&store);
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn unsafe_archives_are_refused_before_anything_is_written() {
    let root = scratch("unsafe");
    let outside = root.join("outside");
    for (extra, why) in [
        (file("../outside", b"pwned"), "unsafe path"),
        (file("world-2026.11/../../outside", b"pwned"), "unsafe path"),
        (file("/tmp/outside", b"pwned"), "unsafe path"),
        (file("C:/outside", b"pwned"), "unsafe path"),
        (file("other/outside", b"pwned"), "is outside world-2026.11/"),
        (
            ("world-2026.11/link".into(), tar::EntryType::Symlink, Vec::new()),
            "is a link",
        ),
        (
            ("world-2026.11/fifo".into(), tar::EntryType::Fifo, Vec::new()),
            "device or special",
        ),
        (file("world-2026.11/countries/layer.json", b"again"), "duplicate"),
        (
            file("world-2026.11/sneaky.py", b"print(1)"),
            "not listed in pack.json",
        ),
    ] {
        let mut items = pack_items("world", "2026.11");
        items.push(extra);
        let mut release = Release::new();
        release.add("world", "2026.11", tar_xz(&items), serde_json::json!({}));
        let store = Store::new(root.join("data"));
        let err = install(&store, &release.index(), "world", &fetcher(&release)).unwrap_err();
        assert!(
            matches!(err, Error::Integrity(ref m) if m.contains(why)),
            "{why}: {err}"
        );
        assert_nothing_installed(&store);
        assert!(!outside.exists());
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn not_an_archive_and_a_lying_manifest_are_refused() {
    let root = scratch("lies");
    let store = Store::new(&root);
    let mut release = Release::new();
    release.add(
        "world",
        "2026.11",
        b"this is not xz".to_vec(),
        serde_json::json!({}),
    );
    let err = install(&store, &release.index(), "world", &fetcher(&release)).unwrap_err();
    assert!(err.to_string().contains("not a valid tar.xz archive"), "{err}");

    let mut items = pack_items("world", "2026.11");
    items[3].2 = b"\x93NUMPY other bytes!".to_vec(); // same length, other bytes
    let mut release = Release::new();
    release.add("world", "2026.11", tar_xz(&items), serde_json::json!({}));
    let err = install(&store, &release.index(), "world", &fetcher(&release)).unwrap_err();
    assert!(
        err.to_string()
            .contains("countries/col/id.npy: sha256 doesn't match pack.json"),
        "{err}"
    );
    assert_nothing_installed(&store);
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn requires_install_first_and_offline_refuses_downloads() {
    let root = scratch("requires");
    let mut release = Release::new();
    release.pack("usa", "2026.11");
    release.add(
        "usa-zip",
        "2026.11",
        tar_xz(&pack_items("usa-zip", "2026.11")),
        serde_json::json!({}),
    );
    let index = release.index();
    assert_eq!(index.get("usa-zip").unwrap().coverage.requires, ["usa"]);
    let store = Store::new(&root);
    let mut offline = InstallOptions {
        allow_download: false,
        ..Default::default()
    };
    let err = store
        .install(&index, "usa-zip", None, &fetcher(&release), &mut offline)
        .unwrap_err();
    assert!(
        matches!(err, Error::Offline(ref m) if m == "usa 2026.11 can't be downloaded"),
        "{err}"
    );
    let f = fetcher(&release);
    install(&store, &index, "usa-zip", &f).unwrap();
    assert_eq!(
        *f.asked.borrow(),
        [
            format!("{BASE}usa-2026.11.tar.xz"),
            format!("{BASE}usa-zip-2026.11.tar.xz")
        ]
    );
    assert_eq!(
        store.installed().unwrap().keys().collect::<Vec<_>>(),
        ["usa", "usa-zip"]
    );

    let err = store
        .install(&index, "world", None, &f, &mut InstallOptions::default())
        .unwrap_err();
    assert!(
        err.to_string()
            .contains("no pack named 'world' (available: usa, usa-zip)"),
        "{err}"
    );
    let err = store
        .install(&index, "usa", Some("2025.01"), &f, &mut InstallOptions::default())
        .unwrap_err();
    assert!(
        err.to_string().contains("offers usa 2026.11, not 2025.01"),
        "{err}"
    );
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn a_damaged_install_is_replaced_and_prune_and_remove_tidy_up() {
    let root = scratch("prune");
    let store = Store::new(&root);
    for v in ["2026.09", "2026.10", "2026.11"] {
        let mut release = Release::new();
        release.pack("world", v);
        install(&store, &release.index(), "world", &fetcher(&release)).unwrap();
    }
    let current = root.join("packs/world-2026.11");
    fs::write(current.join("countries/layer.json"), "tampered").unwrap();
    assert_eq!(store.verify(Some("world")).unwrap().len(), 1);
    let mut release = Release::new();
    release.pack("world", "2026.11");
    install(&store, &release.index(), "world", &fetcher(&release)).unwrap();
    assert_eq!(store.verify(None).unwrap(), Vec::<String>::new());

    assert!(matches!(store.prune(0, None), Err(Error::Invalid(_))));
    let removed = store.prune(1, Some("2026.09")).unwrap();
    assert_eq!(removed, [("world".to_owned(), "2026.10".to_owned())]);
    assert_eq!(store.remove("world", Some("2026.09")).unwrap(), ["2026.09"]);
    assert!(matches!(
        store.remove("world", Some("2026.09")),
        Err(Error::NotInstalled { .. })
    ));
    assert!(matches!(store.remove("../x", None), Err(Error::Invalid(_))));
    assert_eq!(store.remove("world", None).unwrap(), ["2026.11"]);
    assert_nothing_installed(&store);
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn a_pinned_release_holds_each_pack_at_the_version_its_index_lists() {
    let root = scratch("prune-pinned");
    let store = Store::new(&root);
    for v in ["2026.09", "2026.10", "2026.11"] {
        let mut release = Release::new();
        release.pack("world", v);
        install(&store, &release.index(), "world", &fetcher(&release)).unwrap();
    }
    // release 2026.12 lists world from 2026.09, the release that published it, cached as the
    // store caches an index: each entry's url absolute
    let sha = "0".repeat(64);
    let doc = format!(
        r#"{{"schema": 3, "version": "2026.12", "packs": {{"world": {{"path": "2026.09/world-2026.09.pw",
        "url": "https://m.example/2026.09/world-2026.09.pw", "version": "2026.09", "sha256": "{sha}",
        "size_bytes": 1, "kind": "base", "covers": ["*"]}}}}}}"#
    );
    fs::write(store.layout.index(), &doc).unwrap();
    assert_eq!(
        store.pinned("2026.12"),
        [("world".to_owned(), "2026.09".to_owned())].into()
    );
    assert!(store.pinned("2026.11").is_empty()); // another release's index says nothing of it

    // the store caches 2026.12's index, then 2027.01's, which lists world from 2026.11: the
    // pin of 2026.12 still holds world at 2026.09, which prune spares
    let cache = |doc: &str| {
        let index = Index::parse(doc.as_bytes(), "https://m.example/x/index-v3.json").unwrap();
        store.cache_index(&index).unwrap();
    };
    cache(&doc);
    cache(&doc.replace("2026.12", "2027.01").replace("2026.09", "2026.11"));
    assert_eq!(
        store.pinned("2026.12"),
        [("world".to_owned(), "2026.09".to_owned())].into()
    );
    assert!(matches!(store.layout.release_set("../x"), Err(Error::Invalid(_))));
    let removed = store.prune(1, Some("2026.12")).unwrap();
    assert_eq!(removed, [("world".to_owned(), "2026.10".to_owned())]);
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn the_lock_excludes_waits_and_breaks_stale_locks() {
    let root = scratch("lock");
    let path = root.join(".lock");
    let quick = LockOptions {
        wait: Duration::from_millis(200),
        ..LockOptions::default()
    };
    let held = DirLock::acquire(&path, quick).unwrap();
    let err = DirLock::acquire(&path, quick).unwrap_err();
    assert!(matches!(err, Error::Lock(ref m) if m.contains(".lock")), "{err}");
    drop(held);
    assert!(!path.exists());

    fs::write(&path, "12345 someone else\n").unwrap();
    assert!(DirLock::acquire(&path, quick).is_err());
    assert!(path.exists(), "someone else's lock is not ours to delete");
    let stale = LockOptions {
        stale: Duration::ZERO,
        ..quick
    };
    drop(DirLock::acquire(&path, stale).unwrap());
    assert!(!path.exists());
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn concurrent_installs_serialise_on_the_lock() {
    let root = scratch("concurrent");
    let mut release = Release::new();
    release.pack("world", "2026.11");
    let index = release.index();
    let paths: Vec<PathBuf> = std::thread::scope(|s| {
        let handles: Vec<_> = (0..4)
            .map(|_| s.spawn(|| install(&Store::new(&root), &index, "world", &fetcher(&release)).unwrap()))
            .collect();
        handles.into_iter().map(|h| h.join().unwrap()).collect()
    });
    assert!(paths.windows(2).all(|w| w[0] == w[1]));
    let store = Store::new(&root);
    assert_eq!(store.verify(None).unwrap(), Vec::<String>::new());
    assert_eq!(leftovers(&store), Vec::<String>::new());
    assert!(!root.join(".lock").exists());
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn plans_packs_for_countries_with_their_requires() {
    let mut release = Release::new();
    let none = serde_json::json!({});
    for name in ["world", "usa", "can", "usa-parks", "world-water", "rus-sa"] {
        release.add(name, "2026.11", vec![name.len() as u8], none.clone());
    }
    release.add(
        "world-sa",
        "2026.11",
        vec![2],
        serde_json::json!({"kind": "country", "covers": ["HK", "MO"], "share_alike": true}),
    );
    release.add(
        "usa-zip",
        "2026.11",
        vec![1],
        serde_json::json!({"covers": ["US", "PR"]}),
    );
    let index = release.index();
    let set = |items: &[&str]| {
        items
            .iter()
            .map(|s| (*s).to_owned())
            .collect::<BTreeSet<String>>()
    };
    let (us, kinds) = (set(&["US"]), set(&["country", "postal", "water", "base"]));
    let want = Want {
        countries: &us,
        kinds: &kinds,
        usable: None,
        everywhere: false,
        share_alike: false,
    };
    assert_eq!(plan(&index, &set(&[]), &want), ["usa", "usa-zip", "world-water"]);
    assert_eq!(plan(&index, &set(&["usa"]), &want), ["usa-zip", "world-water"]);
    let pr = set(&["PR"]);
    assert_eq!(
        plan(
            &index,
            &set(&[]),
            &Want {
                countries: &pr,
                ..want
            }
        ),
        ["usa", "usa-zip", "world-water"]
    );
    let usable = set(&["usa"]);
    assert_eq!(
        plan(
            &index,
            &set(&[]),
            &Want {
                usable: Some(&usable),
                ..want
            }
        ),
        ["usa"]
    );
    assert_eq!(
        plan(
            &index,
            &set(&[]),
            &Want {
                everywhere: true,
                ..want
            }
        ),
        ["can", "usa", "usa-zip", "world-water"]
    );
    // share-alike packs: never without the opt-in, usable whatever `usable` lists with it
    let (ru_hk, only) = (set(&["RU", "HK"]), set(&["usa"]));
    let sa = Want {
        countries: &ru_hk,
        usable: Some(&only),
        ..want
    };
    assert_eq!(plan(&index, &set(&[]), &sa), Vec::<String>::new());
    assert_eq!(
        plan(
            &index,
            &set(&[]),
            &Want {
                share_alike: true,
                ..sa
            }
        ),
        ["rus-sa", "world-sa"]
    );
    assert_eq!(
        with_requires(&index, &["usa-zip", "world"], &set(&[])),
        ["usa", "usa-zip", "world"]
    );
}

#[test]
fn malformed_indexes_are_refused_and_the_cache_round_trips() {
    let src = "file:///data/index.json";
    for (doc, why) in [
        ("<html>", "not valid JSON"),
        ("[]", "not a JSON object"),
        (r#"{"schema": 2, "packs": {}}"#, "schema 2"),
        (r#"{"packs": {}}"#, "schema None"),
        (r#"{"schema": 1, "packs": []}"#, "no packs table"),
        (r#"{"schema": 1, "packs": {}, "mirrors": "x"}"#, "mirrors"),
        (
            r#"{"schema": 1, "packs": {"world": {"version": "2026.11"}}}"#,
            "url must be",
        ),
        (r#"{"schema": 1, "packs": {"../evil": {}}}"#, "invalid pack name"),
    ] {
        let err = Index::parse(doc.as_bytes(), src).unwrap_err();
        assert!(err.to_string().contains(why), "{doc}: {err}");
    }
    let mut release = Release::new();
    release.pack("world", "2026.11");
    release.mirrors = vec!["../mirror".into()];
    let index = release.index();
    assert_eq!(index.mirrors, ["https://example.invalid/mirror/"]);
    let cached = Index::parse(&index.to_cache_json(), "file:///data/index.json").unwrap();
    assert_eq!(cached.get("world").unwrap().url, index.get("world").unwrap().url);
    assert_eq!(cached.mirrors, index.mirrors);
    assert_eq!(index.mirrors.len(), 1);
    let mine = ["https://mine.invalid/r".to_owned()];
    let copies = index.candidates("world", &mine);
    assert_eq!(copies.len(), 3); // mine, the index's own, its mirror: the cache keeps all three
    assert_eq!(cached.candidates("world", &mine), copies);
    assert_eq!(cached.fetched_from.as_deref(), Some(index.source.as_str()));
    let twice = Index::parse(&cached.to_cache_json(), src).unwrap();
    assert_eq!(twice.candidates("world", &mine), copies);
    assert_eq!(
        cached.get("world").unwrap().coverage,
        index.get("world").unwrap().coverage
    );
}

#[test]
fn the_unpack_helper_writes_nothing_outside() {
    let root = scratch("extract");
    let archive = root.join("a.tar.xz");
    fs::write(
        &archive,
        tar_xz(&[file("top/a/b.bin", b"x"), file("top/a", b"clash")]),
    )
    .unwrap();
    let dest = root.join("dest");
    fs::create_dir(&dest).unwrap();
    let err = crate::archive::safe_extract(&archive, &dest, "top", 1 << 20).unwrap_err();
    assert!(err.to_string().contains("clashes"), "{err}");
    assert!(!Path::new(&root.join("outside")).exists());
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn index_v3_entries_take_the_release_version_and_round_trip_the_cache() {
    let src = "https://example.invalid/r/index-v3.json";
    let sha = "a".repeat(64);
    let doc = format!(
        r#"{{"schema": 3, "version": "2027.01", "packs": {{"world": {{"url": "world-2027.01.pw",
        "sha256": "{sha}", "size_bytes": 10, "installed_bytes": 20, "head_bytes": 4,
        "dir_sha256": "{sha}", "kind": "base", "covers": ["*"], "requires": [], "fallback": [],
        "sources": ["a"]}}}}, "sources": {{"a": {{"title": "A", "url": "u", "licence": "CC-BY-4.0",
        "licence_url": "l", "credit": "c", "notice": "n"}}}}}}"#
    );
    let index = Index::parse(doc.as_bytes(), src).unwrap();
    let world = index.get("world").unwrap();
    assert_eq!((index.schema, index.version.as_deref()), (3, Some("2027.01")));
    assert_eq!((world.version.as_str(), world.schema), ("2027.01", 3));
    assert_eq!(world.head_bytes, Some(4));
    assert_eq!(world.url, "https://example.invalid/r/world-2027.01.pw");
    let cached = Index::parse(&index.to_cache_json(), "file:///data/index.json").unwrap();
    let again = cached.get("world").unwrap();
    assert_eq!(cached.version, index.version);
    assert_eq!(index.sources.of_packs(["world"]).unwrap()["a"].credit, "c");
    assert_eq!(cached.sources, index.sources); // offline too
    assert_eq!(
        (&again.url, again.head_bytes, &again.dir_sha256, again.schema),
        (&world.url, world.head_bytes, &world.dir_sha256, 3)
    );
    for (bad, why) in [
        (doc.replace(r#""version": "2027.01", "#, ""), "no version"),
        (
            doc.replace(r#""url""#, r#""version": "2027.02", "url""#),
            "is after the release's 2027.01",
        ),
        (doc.replace(r#""url""#, r#""path": "../w.pw", "url""#), "'..'"),
        (
            doc.replace(r#""url""#, r#""schema": 2, "url""#),
            "schema must be 3",
        ),
    ] {
        let err = Index::parse(bad.as_bytes(), src).unwrap_err();
        assert!(err.to_string().contains(why), "{bad}: {err}");
    }
}

#[test]
fn index_v3_paths_are_found_under_every_mirrors_base() {
    let sha = "a".repeat(64);
    let doc = format!(
        r#"{{"schema": 3, "version": "2026.12.2", "mirrors": ["https://gh.example/r/download/2026.12.2/"],
        "packs": {{
        "world": {{"path": "2026.12.1/world-2026.12.1.pw", "version": "2026.12.1", "sha256": "{sha}",
            "size_bytes": 10, "kind": "base", "covers": ["*"]}},
        "usa": {{"path": "2026.12.2/usa-2026.12.2.pw", "sha256": "{sha}", "size_bytes": 10,
            "kind": "country", "covers": ["US"]}}}}}}"#
    );
    // read from a release's directory: its base is the directory above
    let index = Index::parse(doc.as_bytes(), "https://m.example/pw/2026.12.2/index-v3.json").unwrap();
    let world = index.get("world").unwrap();
    assert_eq!(
        (world.version.as_str(), world.path.as_deref()),
        ("2026.12.1", Some("2026.12.1/world-2026.12.1.pw"))
    );
    assert_eq!(index.get("usa").unwrap().version, "2026.12.2");
    assert_eq!(
        index.candidates(
            "world",
            &["/srv/copy/2026.12.2".into(), "https://c.example/pw".into()]
        ),
        [
            "file:///srv/copy/2026.12.1/world-2026.12.1.pw",
            "https://c.example/pw/2026.12.1/world-2026.12.1.pw",
            "https://m.example/pw/2026.12.1/world-2026.12.1.pw",
            "https://gh.example/r/download/2026.12.1/world-2026.12.1.pw",
        ]
    );
    // GitHub's latest release isn't a release's directory: the index's mirror is the base
    let latest = Index::parse(
        doc.as_bytes(),
        "https://gh.example/r/latest/download/index-v3.json",
    )
    .unwrap();
    assert_eq!(
        latest.get("world").unwrap().url,
        "https://gh.example/r/download/2026.12.1/world-2026.12.1.pw"
    );
    // the cache keeps the path, so the same copies are tried offline
    let cached = Index::parse(&index.to_cache_json(), "file:///data/index.json").unwrap();
    assert_eq!(cached.get("world"), index.get("world"));
    assert_eq!(cached.candidates("world", &[]), index.candidates("world", &[]));
    // no base to join a path to
    let alone = doc.replace(r#""mirrors": ["https://gh.example/r/download/2026.12.2/"],"#, "");
    let err = Index::parse(alone.as_bytes(), "file:///srv/r/index-v3.json").unwrap_err();
    assert!(err.to_string().contains("no base"), "{err}");
}
