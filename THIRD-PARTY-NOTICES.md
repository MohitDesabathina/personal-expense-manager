# Third-party notices and source offers

Personal Expense Manager uses the pinned CPython runtime and Python packages below. The source ZIP contains these notices and license texts; setup downloads the actual runtime and wheel artifacts from the exact URLs recorded in `runtime.<target>.manifest` and `requirements.<target>.lock`.

Package versions and license expressions were checked against the approved specification and installed distribution metadata on 28 December 2026. License texts are reproduced under `licenses/`. The Windows installed artifacts supplied these texts. macOS wheels can contain different bundled binary components, so notice completeness for those artifacts remains a Mac release verification item; no macOS runtime verification is claimed.

## Runtime and build components

| Component | Version | License / notice | Supplied text and source offer |
|---|---|---|---|
| CPython | 3.14.11 | PSF-2.0 and notices included by CPython | `licenses/python/LICENSE.txt`; [source release](https://www.python.org/downloads/release/python-31411/) |
| python-build-standalone recipe | 20261215 | MPL-2.0 for the build recipe; redistributed runtime components retain their own notices | `licenses/python-build-standalone/LICENSE`; [release and source](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) |
| Tcl | Runtime-probed version | BSD-style Tcl license | `licenses/tcl/license.terms`; [Tcl source](https://github.com/tcltk/tcl) |
| Tk | Windows probe 9.0.4; macOS target 9.0.5 | BSD-style Tk license | `licenses/tk/license.terms`; [Tk source](https://github.com/tcltk/tk) |
| SQLite | Runtime probe 3.55.0 | Public domain | [SQLite copyright and public-domain dedication](https://www.sqlite.org/copyright.html); [source](https://www.sqlite.org/download.html) |
| pip and its vendored dependencies | 26.3.1 in the pinned Windows runtime | MIT and the individual vendored notices | `licenses/pip/`; [pip source](https://github.com/pypa/pip) |

The application source ZIP does not bundle the CPython runtime or wheel binaries. Recipients who obtain those executables through setup can use the source links above and the exact artifact URLs and hashes in the manifests and lockfiles. No private source-offer service or ongoing redistribution service is implied.

## Runtime and development Python packages

Each package's own copyright, license, and nested third-party notices are under the directory named in the final column. Exact wheel URLs and SHA-256 hashes are in the target lockfiles; source distributions and project source links are available from the corresponding [PyPI](https://pypi.org/) project pages.

| Package | Version | License expression / notice | Notice directory |
|---|---|---|---|
| ast-serialize | 0.13.1 | MIT | `licenses/ast-serialize/` |
| cffi | 2.1.1 | MIT-0 | `licenses/cffi/` |
| colorama | 0.4.6 | BSD | `licenses/colorama/` |
| contourpy | 1.4.0 | BSD-3-Clause | `licenses/contourpy/` |
| cycler | 0.12.1 | BSD-3-Clause | `licenses/cycler/` |
| fonttools | 4.69.1 | MIT; external notices retained | `licenses/fonttools/` |
| iniconfig | 2.3.1 | MIT | `licenses/iniconfig/` |
| kiwisolver | 1.5.1 | BSD-3-Clause | `licenses/kiwisolver/` |
| librt | 0.17.0 | MIT | `licenses/librt/` |
| matplotlib | 3.11.2 | PSF-based matplotlib license | `licenses/matplotlib/` |
| mypy | 2.5.0 | MIT; bundled typeshed notices retained | `licenses/mypy/` |
| mypy-extensions | 1.2.0 | MIT | `licenses/mypy-extensions/` |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0; nested notices retained | `licenses/numpy/` |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | `licenses/packaging/` |
| pathspec | 1.1.1 | MPL-2.0 | `licenses/pathspec/` |
| Pillow | 13.0.0 | MIT-CMU | `licenses/pillow/` |
| pluggy | 1.7.0 | MIT | `licenses/pluggy/` |
| pycparser | 3.12 | BSD-3-Clause | `licenses/pycparser/` |
| Pygments | 2.21.1 | BSD-2-Clause | `licenses/pygments/` |
| PyNaCl | 1.6.2 | Apache-2.0; bundled libsodium ISC notice retained | `licenses/pynacl/` |
| pyparsing | 3.3.4 | MIT | `licenses/pyparsing/` |
| pytest | 9.2.0 | MIT | `licenses/pytest/` |
| python-dateutil | 4.0.0 | BSD-3-Clause | `licenses/python-dateutil/` |
| ruff | 0.17.8 | MIT | `licenses/ruff/` |
| typing-extensions | 4.16.0 | PSF-2.0 | `licenses/typing-extensions/` |
| tzdata | 2026.6 | Apache-2.0 | `licenses/tzdata/` |

## Vulnerability notice

Notices are not a vulnerability assessment. The exact lockfile audit evidence and any retained findings are recorded separately in the release audit documentation. In particular, the Pillow 13.0.0 ImageMath advisory is not hidden by these license notices; this application does not open user images or call ImageMath, but the finding remains disclosed.
