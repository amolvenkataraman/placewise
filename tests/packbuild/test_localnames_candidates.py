def test_write_gz_repeats_its_bytes(tmp_path, monkeypatch):
    # no timestamp in the gzip header: a names table written twice is the same bytes
    import time

    from packbuild.localnames.candidates import write_gz

    paths = [tmp_path / d / "names.tsv.gz" for d in ("a", "b")]
    for i, p in enumerate(paths):
        p.parent.mkdir()
        monkeypatch.setattr(time, "time", lambda i=i: 1_800_000_000.0 + 1000 * i)
        with write_gz(p) as f:
            f.write("fid\tname\nworld/countries/iso:FR\tFrance\n")
    assert paths[0].read_bytes()[4:8] == bytes(4) and paths[0].read_bytes() == paths[1].read_bytes()
