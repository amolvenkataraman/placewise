# placewise

Read [CONTRIBUTING.md](CONTRIBUTING.md) first; it has the commands and the conventions.

- **Public API:** it shows the data faithfully and never offers a shape that misrepresents it. What is
  unknown, disputed, approximate or derived is visible as such.
- **A defect found by hand gets a check that catches it first.** Data: `packbuild/quality.py`, which runs
  over the finished packs. Code: a test. Run the check over the whole release, not only the place
  reported, then fix or list everything it finds (placewise-data's `known-gaps.pkl`). A new check must
  flag the release that had the defect.
- **Where issues go:** a wrong answer in
  [placewise-data](https://github.com/amolvenkataraman/placewise-data/issues), a software fault here. The
  steps are in placewise-data's
  [docs/data-bugs.md](https://github.com/amolvenkataraman/placewise-data/blob/main/docs/data-bugs.md).
- Limits we accept are in [docs/limits.md](docs/limits.md).
