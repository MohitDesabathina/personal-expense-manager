# OSV lockfile audit — requirements.windows-x64.lock

- Started UTC: `2026-12-30T01:46:21.635307+00:00`
- Finished UTC: `2026-12-30T01:46:22.354963+00:00`
- Lockfile SHA-256: `a5f7de4386fc187ef34de19d7304ee912818d7bd0cb4d6d99748be6306e461e8`
- Exact hashed PyPI pins queried: **26**
- API: OSV.dev `/v1/querybatch`, with `/v1/vulns/{id}` for every match
- Packages with at least one OSV match: **1**
- Vulnerability/package matches: **1**

This is an exact-version OSV query, not a reachability proof or a guarantee that no vulnerability exists.
Raw request results and full vulnerability details are retained in the adjacent JSON file.

| Package | Version | OSV matches |
|---|---|---|
| ast-serialize | 0.13.1 | None returned |
| cffi | 2.1.1 | None returned |
| colorama | 0.4.6 | None returned |
| contourpy | 1.4.0 | None returned |
| cycler | 0.12.1 | None returned |
| fonttools | 4.69.1 | None returned |
| iniconfig | 2.3.1 | None returned |
| kiwisolver | 1.5.1 | None returned |
| librt | 0.17.0 | None returned |
| matplotlib | 3.11.2 | None returned |
| mypy | 2.5.0 | None returned |
| mypy-extensions | 1.2.0 | None returned |
| numpy | 2.5.5 | None returned |
| packaging | 26.4 | None returned |
| pathspec | 1.1.1 | None returned |
| Pillow | 13.0.0 | [GHSA-rr9w-vmjp-9cg9](https://osv.dev/vulnerability/GHSA-rr9w-vmjp-9cg9) |
| pluggy | 1.7.0 | None returned |
| pycparser | 3.12 | None returned |
| Pygments | 2.21.1 | None returned |
| PyNaCl | 1.6.2 | None returned |
| pyparsing | 3.3.4 | None returned |
| pytest | 9.2.0 | None returned |
| python-dateutil | 4.0.0 | None returned |
| ruff | 0.17.8 | None returned |
| typing-extensions | 4.16.0 | None returned |
| tzdata | 2026.6 | None returned |

## Match details

### Pillow 13.0.0 — GHSA-rr9w-vmjp-9cg9

- Summary: Pillow: ImageMath integer division and modulo can trigger a hardware exception
- Published: `2026-12-22T00:26:04Z`; modified: `2026-12-22T00:45:13.627279936Z`
- Aliases: CVE-2026-137940

