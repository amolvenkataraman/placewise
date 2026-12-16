"""Where installed packs came from (#15): `placewise data verify --provenance`.

Each data release from 2026.12 publishes `build-manifest.json` (the code and lockfile commits it
was built from, and the SHA-256 of every input and output), and placewise-data's attest workflow
attests every published file with Sigstore (`actions/attest-build-provenance`: one SLSA provenance
statement whose subjects are the release's files). For each release version installed, `check`

1. fetches that release's `build-manifest.json`;
2. has the verifier check the Sigstore attestation of the manifest: signed by placewise-data's
   attest workflow (`.github/workflows/attest.yml`) through GitHub's OIDC issuer, logged in the
   public-good transparency log; the verified statement's subjects are what the release attested;
3. checks each installed pack's published digest (placewise-store's `published_sha256`: the `.pw`
   as published, or the hash recorded in an inflated one) against the manifest's outputs and the
   attested subjects.

Two verifiers, either enough: `SigstoreVerifier` (the `sigstore` package, `pip install
'placewise[provenance]'`; bundles from GitHub's attestations API) and `GhVerifier` (the GitHub CLI,
`gh attestation verify`). Packs installed as schema-2 directories (data 2026.11.1 and before)
keep no published file and have no manifest; they are reported, not failed silently.
"""

import hashlib
import json
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

from placewise.constants import store as const

from . import net
from .errors import DownloadError, StoreError

REPO = "amolvenkataraman/placewise-data"
SIGNER_WORKFLOW = f"{REPO}/.github/workflows/attest.yml"
ISSUER = "https://token.actions.githubusercontent.com"
PREDICATE = "https://slsa.dev/provenance/v1"
MANIFEST = "build-manifest.json"
MANIFEST_MAX_BYTES = 32 * 1024 * 1024  # thousands of inputs at a few hundred bytes each
BUNDLE_MAX_BYTES = 4 * 1024 * 1024
ATTESTATIONS_API = "https://api.github.com/repos/{repo}/attestations/sha256:{digest}"


class ProvenanceError(StoreError):
    """An attestation that is missing or doesn't verify, or a verifier that can't run."""


def manifest_url(version, repo=REPO):
    return f"https://github.com/{repo}/releases/download/{version}/{MANIFEST}"


def check(store, verifier, name=None, manifests=None, fetch=None):
    """(checked, problems): one line per installed pack (every one, or every version of `name`)
    whose published file is in its release's attested manifest, and one per problem. `manifests`
    maps a version to a local build-manifest.json to use instead of downloading it;
    `fetch(url, limit)` -> bytes."""
    fetch = fetch or net.fetch_bytes
    by_version = defaultdict(list)
    problems = []
    for pack, versions in sorted(store.installed().items()):
        if name not in (None, pack):
            continue
        for version in versions:
            sha = store.published_sha256(pack, version)
            if sha is None:
                problems.append(
                    f"{pack}-{version}: a schema-2 pack directory; releases before data 2026.12 have no "
                    "build manifest or attestation"
                )
            else:
                by_version[version].append((pack, sha))
    checked = []
    for version, packs in sorted(by_version.items()):
        try:
            found = _check_release(version, packs, verifier, (manifests or {}).get(version), fetch)
        except StoreError as e:
            problems.append(f"data {version}: {e}")
            continue
        checked += found[0]
        problems += found[1]
    return checked, problems


def _check_release(version, packs, verifier, local, fetch):
    data = Path(local).read_bytes() if local else fetch(manifest_url(version), MANIFEST_MAX_BYTES)
    try:
        doc = json.loads(data)
        outputs = {o["name"]: o["sha256"] for o in doc["outputs"]}
    except (ValueError, KeyError, TypeError) as e:
        raise ProvenanceError(f"{MANIFEST} is not a build manifest ({e})") from None
    if doc.get("release") != version:
        raise ProvenanceError(f"{MANIFEST} describes release {doc.get('release')!r}, not {version}")
    subjects = verifier.subjects(data, _sha256(data))
    if _sha256(data) not in subjects:
        raise ProvenanceError(f"the attestation doesn't cover this {MANIFEST}")
    code, lock = doc.get("code", {}).get("commit"), doc.get("data", {}).get("commit")
    checked, problems = [], []
    for name, sha in packs:
        file = f"{name}-{version}{const.PACK_FILE_SUFFIX}"
        if outputs.get(file) != sha:
            problems.append(f"{file}: sha256 {sha} is not the one {MANIFEST} lists ({outputs.get(file)})")
        elif sha not in subjects:
            problems.append(f"{file}: listed in {MANIFEST} but not attested")
        else:
            checked.append(f"{file}: attested, built from placewise {code} and placewise-data {lock}")
    return checked, problems


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _subject_digests(statement):
    """The sha256 digests a verified in-toto statement's subjects name."""
    if statement.get("predicateType") != PREDICATE:
        return set()
    return {s.get("digest", {}).get("sha256") for s in statement.get("subject", [])} - {None}


class GhVerifier:
    """`gh attestation verify`: the GitHub CLI fetches and verifies the attestation."""

    def __init__(self, repo=REPO, workflow=SIGNER_WORKFLOW, gh=None):
        self.repo, self.workflow = repo, workflow
        self.gh = gh or shutil.which("gh")
        if not self.gh:
            raise ProvenanceError("the GitHub CLI (gh) is not on PATH")

    def subjects(self, data, digest):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / MANIFEST
            path.write_bytes(data)
            cmd = [self.gh, "attestation", "verify", str(path), "--repo", self.repo]
            cmd += ["--signer-workflow", self.workflow, "--predicate-type", PREDICATE, "--format", "json"]
            done = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if done.returncode != 0:
            raise ProvenanceError(f"gh attestation verify: {done.stderr.strip() or done.returncode}")
        found = set()
        for result in json.loads(done.stdout):
            found |= _subject_digests(result["verificationResult"]["statement"])
        return found


class SigstoreVerifier:
    """The `sigstore` package: bundles from GitHub's attestations API, verified against
    Sigstore's public-good trust root."""

    def __init__(self, repo=REPO, workflow=SIGNER_WORKFLOW, fetch=None):
        try:
            from sigstore.models import Bundle
            from sigstore.verify import Verifier, policy
        except ImportError:
            raise ProvenanceError(
                "the sigstore package is not installed: pip install 'placewise[provenance]'"
            ) from None
        self.repo, self.workflow = repo, workflow
        self.fetch = fetch or net.fetch_bytes
        self._bundle, self._verifier = Bundle, Verifier.production()
        self._policy = policy.AllOf(
            [policy.OIDCIssuer(ISSUER), policy.GitHubWorkflowRepository(repo), _SignerWorkflow(workflow)]
        )

    def subjects(self, data, digest):
        url = ATTESTATIONS_API.format(repo=self.repo, digest=digest)
        try:
            listed = json.loads(self.fetch(url, BUNDLE_MAX_BYTES)).get("attestations", [])
        except DownloadError as e:
            raise ProvenanceError(f"no attestation found for sha256:{digest} ({e})") from None
        found, errors = set(), []
        for item in listed:
            try:
                bundle = self._bundle.from_json(self._bundle_bytes(item))
                kind, payload = self._verifier.verify_dsse(bundle, self._policy)
            except Exception as e:  # sigstore raises several types; each one is a failed bundle
                errors.append(f"{type(e).__name__}: {e}")
                continue
            if kind == "application/vnd.in-toto+json":
                found |= _subject_digests(json.loads(payload))
        if digest not in found:
            detail = "; ".join(errors) or "none signed by " + self.workflow
            raise ProvenanceError(f"no verified attestation for sha256:{digest} ({detail})")
        return found

    def _bundle_bytes(self, item):
        if item.get("bundle"):
            return json.dumps(item["bundle"])
        return unsnappy(self.fetch(item["bundle_url"], BUNDLE_MAX_BYTES))


class _SignerWorkflow:
    """The certificate was issued to a run of `workflow` (<owner>/<repo>/<path>), at any ref: what
    `gh attestation verify --signer-workflow` enforces."""

    def __init__(self, workflow):
        self.prefix = f"https://github.com/{workflow}@"

    def verify(self, cert):
        from cryptography.x509 import SubjectAlternativeName, UniformResourceIdentifier
        from sigstore.verify.policy import VerificationError

        sans = cert.extensions.get_extension_for_class(SubjectAlternativeName).value
        uris = sans.get_values_for_type(UniformResourceIdentifier)
        if not any(u.startswith(self.prefix) for u in uris):
            raise VerificationError(f"signed by {uris}, not {self.prefix}...")


def default_verifier(via=None):
    """The verifier `via` names ("sigstore" or "gh"), or the first that can run."""
    if via == "gh":
        return GhVerifier()
    if via == "sigstore":
        return SigstoreVerifier()
    try:
        return SigstoreVerifier()
    except ProvenanceError as no_sigstore:
        if shutil.which("gh"):
            return GhVerifier()
        raise ProvenanceError(f"{no_sigstore}, or install the GitHub CLI (gh)") from None


def unsnappy(data):
    """Decompress a Snappy block (GitHub serves attestation bundles as `.json.sn`)."""
    data = bytes(data)
    size, i, shift = 0, 0, 0
    while True:
        if i >= len(data) or shift > 28:
            raise ProvenanceError("a damaged snappy block")
        b = data[i]
        i += 1
        size |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            break
    if size > BUNDLE_MAX_BYTES * 4:
        raise ProvenanceError("a snappy block too large for an attestation bundle")
    out = bytearray()
    while i < len(data):
        tag = data[i]
        i += 1
        if tag & 3 == 0:  # literal
            n = tag >> 2
            if n >= 60:
                width = n - 59
                n = int.from_bytes(_take(data, i, width), "little")
                i += width
            out += _take(data, i, n + 1)
            i += n + 1
            continue
        if tag & 3 == 1:
            n, offset = 4 + ((tag >> 2) & 7), ((tag >> 5) << 8) | _take(data, i, 1)[0]
            i += 1
        else:
            width = 2 if tag & 3 == 2 else 4
            n, offset = 1 + (tag >> 2), int.from_bytes(_take(data, i, width), "little")
            i += width
        if not 0 < offset <= len(out):
            raise ProvenanceError("a damaged snappy block")
        for _ in range(n):  # copies may overlap what they write
            out.append(out[-offset])
    if len(out) != size:
        raise ProvenanceError("a damaged snappy block")
    return bytes(out)


def _take(data, i, n):
    if i + n > len(data):
        raise ProvenanceError("a damaged snappy block")
    return data[i : i + n]
