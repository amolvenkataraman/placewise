"""placewise.store.archive: checking a pack directory against its pack.json (placewise-store's check,
which hashes several files at once)."""

import hashlib
import json

import pytest

from placewise.constants import store as const
from placewise.store import archive


def write_pack(root, files, listed):
    root.mkdir()
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    doc = {"schema": const.PACK_SCHEMA, "name": "world", "version": "2026.11", "files": listed}
    (root / const.PACK_MANIFEST).write_text(json.dumps(doc))


def damaged_pack(root):
    """40 files; some resized, some rewritten with the same size, some missing, one unlisted."""
    files = {f"layer{i % 4}/col/c{i:02}.npy": bytes([i]) * (1000 + i) for i in range(40)}
    listed = {rel: {"sha256": hashlib.sha256(d).hexdigest(), "size": len(d)} for rel, d in files.items()}
    for i in range(0, 40, 7):
        files[f"layer{i % 4}/col/c{i:02}.npy"] += b"x"  # wrong size
    for i in range(3, 40, 9):
        files[f"layer{i % 4}/col/c{i:02}.npy"] = b"y" * (1000 + i)  # same size, wrong bytes
    for i in (5, 22):
        del files[f"layer{i % 4}/col/c{i:02}.npy"]
    files["layer0/extra.bin"] = b"z"
    write_pack(root, files, listed)


def test_problems_come_in_file_order_whichever_file_is_hashed_first(tmp_path):
    damaged_pack(tmp_path / "world-2026.11")
    found = archive.check_pack_dir(tmp_path / "world-2026.11", "world", "2026.11", "its name")
    for _ in range(3):
        assert archive.check_pack_dir(tmp_path / "world-2026.11", "world", "2026.11", "its name") == found
    assert len(found) == 6 + 5 + 2 + 1 - 1  # c21 is both resized and rewritten: one problem
    assert found[-1] == f"layer0/extra.bin: not listed in {const.PACK_MANIFEST}"
    listed = [p.split(":")[0] for p in found[:-1]]
    assert listed == sorted(listed)
    assert "layer1/col/c05.npy: listed in pack.json but missing" in found
    assert "layer3/col/c03.npy: sha256 doesn't match pack.json" in found
    assert "layer0/col/c00.npy: 1001 bytes, pack.json says 1000" in found


def test_large_and_empty_files_hash_right(tmp_path):
    big = bytes(range(256)) * (3 * 1024 * 1024 // 256 + 7)  # more than one read buffer
    files = {"big.bin": big, "empty.bin": b""}
    listed = {rel: {"sha256": hashlib.sha256(d).hexdigest(), "size": len(d)} for rel, d in files.items()}
    write_pack(tmp_path / "world-2026.11", files, listed)
    assert archive.check_pack_dir(tmp_path / "world-2026.11", "world", "2026.11", "its name") == []
    listed["big.bin"]["sha256"] = hashlib.sha256(big[:-1] + b"x").hexdigest()
    write_pack(tmp_path / "again", files, listed)
    assert archive.check_pack_dir(tmp_path / "again", "world", "2026.11", "its name") == [
        "big.bin: sha256 doesn't match pack.json"
    ]


@pytest.mark.parametrize(
    ("manifest", "problem"),
    [
        (None, "pack.json is missing"),
        ("{not json", "pack.json is unreadable"),
        ("[]", "pack.json is not a JSON object"),
        ('{"schema": 3}', "pack.json has schema 3; this placewise reads schemas [1, 2]"),
        ('{"schema": 2, "name": "can", "version": "2026.11", "files": {}}', "pack.json says can 2026.11"),
        ('{"schema": 2, "name": "world", "version": "2026.11"}', "pack.json has no files table"),
        (
            '{"schema": 2, "name": "world", "version": "2026.11", "files": {"../x": {}}}',
            "pack.json lists an unsafe path '../x'",
        ),
    ],
)
def test_manifest_problems(tmp_path, manifest, problem):
    root = tmp_path / "world-2026.11"
    root.mkdir()
    if manifest is not None:
        (root / const.PACK_MANIFEST).write_text(manifest)
    found = archive.check_pack_dir(root, "world", "2026.11", "its name")
    assert any(p.startswith(problem) for p in found), found
