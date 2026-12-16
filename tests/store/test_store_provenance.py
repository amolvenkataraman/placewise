"""`placewise data verify --provenance` (#15): installed packs against their release's build
manifest and its Sigstore attestation (placewise.store.provenance). Verifiers are stubbed: nothing
here touches the network, gh or Sigstore. Both real verifiers were checked by hand against a
published attestation of the same shape (one SLSA statement over many files)."""

import hashlib
import json
import subprocess
import sys

import pytest

from placewise.cli import main
from placewise.store import provenance
from placewise.store.errors import DownloadError

V = "2027.01"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


WORLD, USA = _sha(b"world"), _sha(b"usa")


class FakeStore:
    def __init__(self, packs):
        self.packs = packs  # {(name, version): published sha256 or None}

    def installed(self):
        found = {}
        for name, version in sorted(self.packs):
            found.setdefault(name, []).append(version)
        return found

    def published_sha256(self, name, version):
        return self.packs[(name, version)]


class FakeVerifier:
    """Attests `subjects` (and the manifest itself unless told otherwise)."""

    def __init__(self, subjects=(), manifest=True, error=None):
        self.extra, self.manifest, self.error, self.seen = set(subjects), manifest, error, []

    def subjects(self, data, digest):
        self.seen.append(digest)
        if self.error:
            raise provenance.ProvenanceError(self.error)
        return self.extra | ({digest} if self.manifest else set())


def _manifest(version=V, outputs=(("world", WORLD), ("usa", USA))):
    doc = {
        "schema": 1,
        "release": version,
        "code": {"repo": "amolvenkataraman/placewise", "commit": "c0" * 20, "dirty": False},
        "data": {"repo": "amolvenkataraman/placewise-data", "commit": "d0" * 20, "dirty": False},
        "inputs": [],
        "outputs": [{"name": f"{n}-{version}.pw", "sha256": s, "size": 1} for n, s in outputs],
    }
    return json.dumps(doc).encode()


def _fetcher(*manifests):
    urls = {provenance.manifest_url(json.loads(m)["release"]): m for m in manifests}
    seen = []

    def fetch(url, limit):
        seen.append(url)
        if url not in urls:
            raise DownloadError(f"{url}: HTTP 404")
        return urls[url]

    fetch.seen = seen
    return fetch


STORE = FakeStore({("world", V): WORLD, ("usa", V): USA})


def test_every_installed_pack_attested_under_its_manifest():
    verifier, fetch = FakeVerifier({WORLD, USA}), _fetcher(_manifest())
    checked, problems = provenance.check(STORE, verifier, fetch=fetch)
    assert problems == []
    built = f"attested, built from placewise {'c0' * 20} and placewise-data {'d0' * 20}"
    assert checked == [f"usa-{V}.pw: {built}", f"world-{V}.pw: {built}"]
    url = f"https://github.com/amolvenkataraman/placewise-data/releases/download/{V}/build-manifest.json"
    assert fetch.seen == [url]
    assert verifier.seen == [_sha(_manifest())]  # the manifest's attestation, once per release


def test_a_pack_not_in_the_manifest_or_not_attested_is_a_problem():
    other = FakeStore({("world", V): _sha(b"changed"), ("usa", V): USA})
    _, problems = provenance.check(other, FakeVerifier({USA}), fetch=_fetcher(_manifest()))
    changed = _sha(b"changed")
    assert problems == [f"world-{V}.pw: sha256 {changed} is not the one build-manifest.json lists ({WORLD})"]
    _, problems = provenance.check(STORE, FakeVerifier({USA}), fetch=_fetcher(_manifest()))
    assert problems == [f"world-{V}.pw: listed in build-manifest.json but not attested"]


def test_a_manifest_the_attestation_does_not_cover_fails_its_release():
    uncovered = FakeVerifier({WORLD, USA}, manifest=False)
    _, problems = provenance.check(STORE, uncovered, fetch=_fetcher(_manifest()))
    assert problems == [f"data {V}: the attestation doesn't cover this build-manifest.json"]
    failing = FakeVerifier(error="no attestation found")
    _, problems = provenance.check(STORE, failing, fetch=_fetcher(_manifest()))
    assert problems == [f"data {V}: no attestation found"]


def test_a_missing_wrong_or_malformed_manifest_fails_its_release():
    _, problems = provenance.check(STORE, FakeVerifier(), fetch=_fetcher())
    assert problems[0].startswith(f"data {V}: ") and "404" in problems[0]
    wrong = _manifest().replace(V.encode(), b"2027.02")
    _, problems = provenance.check(STORE, FakeVerifier(), fetch=lambda url, limit: wrong)
    assert problems == [f"data {V}: build-manifest.json describes release '2027.02', not {V}"]
    _, problems = provenance.check(STORE, FakeVerifier(), fetch=lambda url, limit: b"{}")
    assert "is not a build manifest" in problems[0]


def test_schema_2_directories_are_reported_and_name_filters(tmp_path):
    store = FakeStore({("world", "2026.11.1"): None, ("world", V): WORLD, ("usa", V): USA})
    checked, problems = provenance.check(store, FakeVerifier({WORLD, USA}), fetch=_fetcher(_manifest()))
    assert len(checked) == 2
    assert problems == [
        "world-2026.11.1: a schema-2 pack directory; releases before data 2026.12 have no build manifest or "
        "attestation"
    ]
    checked, _ = provenance.check(store, FakeVerifier({WORLD, USA}), name="usa", fetch=_fetcher(_manifest()))
    assert [c.split(":")[0] for c in checked] == [f"usa-{V}.pw"]
    local = tmp_path / "build-manifest.json"
    local.write_bytes(_manifest())
    verifier = FakeVerifier({WORLD, USA})
    checked, problems = provenance.check(STORE, verifier, manifests={V: local}, fetch=_fetcher())
    assert len(checked) == 2 and problems == []


# --- the verifiers -------------------------------------------------------------------------------


def _statement(*digests, predicate=provenance.PREDICATE):
    subject = [{"name": f"f{i}", "digest": {"sha256": d}} for i, d in enumerate(digests)]
    return {"_type": "https://in-toto.io/Statement/v1", "subject": subject, "predicateType": predicate}


def test_gh_verifier_runs_gh_attestation_verify_with_the_signer_workflow(monkeypatch):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        with open(cmd[3], "rb") as f:
            assert f.read() == b"manifest"  # the bytes, as build-manifest.json
        out = [
            {"verificationResult": {"statement": _statement(WORLD, USA)}},
            {"verificationResult": {"statement": _statement(_sha(b"x"), predicate="https://other")}},
        ]
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

    monkeypatch.setattr(provenance.subprocess, "run", run)
    assert provenance.GhVerifier(gh="gh").subjects(b"manifest", WORLD) == {WORLD, USA}
    [cmd] = calls
    assert cmd[:3] == ["gh", "attestation", "verify"] and cmd[3].endswith("build-manifest.json")
    assert cmd[4:] == [
        "--repo", "amolvenkataraman/placewise-data",
        "--signer-workflow", "amolvenkataraman/placewise-data/.github/workflows/attest.yml",
        "--predicate-type", "https://slsa.dev/provenance/v1",
        "--format", "json",
    ]  # fmt: skip
    failed = subprocess.CompletedProcess([], 1, "", "Error: no attestations found")
    monkeypatch.setattr(provenance.subprocess, "run", lambda cmd, **kw: failed)
    with pytest.raises(provenance.ProvenanceError, match="no attestations found"):
        provenance.GhVerifier(gh="gh").subjects(b"manifest", WORLD)


def test_without_sigstore_or_gh_the_error_says_how_to_get_one(monkeypatch):
    monkeypatch.setitem(sys.modules, "sigstore", None)  # import sigstore raises ImportError
    with pytest.raises(provenance.ProvenanceError, match=r"pip install 'placewise\[provenance\]'"):
        provenance.default_verifier("sigstore")
    monkeypatch.setattr(provenance.shutil, "which", lambda name: None)
    with pytest.raises(provenance.ProvenanceError, match="or install the GitHub CLI"):
        provenance.default_verifier()
    with pytest.raises(provenance.ProvenanceError, match="not on PATH"):
        provenance.default_verifier("gh")
    monkeypatch.setattr(provenance.shutil, "which", lambda name: "/usr/bin/gh")
    assert isinstance(provenance.default_verifier(), provenance.GhVerifier)


def test_unsnappy_reads_literals_and_overlapping_copies():
    # varint length 13; literal "abcd"; copy (1-byte offset) 4 from 4 back; copy (2-byte offset)
    # 5 from 1 back, overlapping what it writes
    block = bytes([13, 3 << 2]) + b"abcd" + bytes([0b000_000_01, 4]) + bytes([(4 << 2) | 2, 1, 0])
    assert provenance.unsnappy(block) == b"abcdabcddddddd"[:13]
    long = b"x" * 70  # a literal of 60 bytes or more carries its length in extra bytes
    assert provenance.unsnappy(bytes([70, 60 << 2, 69]) + long) == long
    for damaged in (block[:-1], bytes([13, 0b000_000_01, 9]), bytes([0x80])):
        with pytest.raises(provenance.ProvenanceError, match="snappy"):
            provenance.unsnappy(damaged)


# --- the command line ----------------------------------------------------------------------------


def test_cli_verify_provenance(capsys, tmp_path, monkeypatch):
    seen = {}

    def check(store, verifier, name=None, manifests=None, fetch=None):
        seen.update(verifier=verifier, name=name, manifests=manifests)
        return [f"world-{V}.pw: attested"], []

    marker = object()
    monkeypatch.setattr(provenance, "default_verifier", lambda via: (marker, via)[0])
    monkeypatch.setattr(provenance, "check", check)
    argv = ["--data-dir", str(tmp_path), "data", "verify", "--provenance", "--manifest", f"{V}=m.json"]
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert f"world-{V}.pw: attested" in out and "ok: 1 pack(s) attested" in out
    assert seen == {"verifier": marker, "name": None, "manifests": {V: "m.json"}}

    monkeypatch.setattr(provenance, "check", lambda *a, **kw: ([], ["data 2027.01: no attestation"]))
    assert main(argv) == 1
    assert "1 provenance problem(s)" in capsys.readouterr().err
    assert main([*argv[:-1], "nonsense"]) == 2
    assert main(["--offline", *argv]) == 1
    assert "needs the network" in capsys.readouterr().err
