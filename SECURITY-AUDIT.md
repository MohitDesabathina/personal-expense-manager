# Dependency security audit

**Audit date:** 29 December 2026 (local time)  
**Method:** Exact PyPI package/version queries to OSV.dev `/v1/querybatch`, followed by `/v1/vulns/{id}` for every returned match.

This is an exact-version vulnerability-database audit, not a guarantee that no vulnerability exists and not proof that a matched vulnerable path is reachable. Raw responses and full returned vulnerability details are retained beside this file.

| Target | Lockfile | Audit evidence | Result |
|---|---|---|---|
| Windows x64 | `requirements.windows-x64.lock`, SHA-256 `a5f7de4386fc187ef34de19d7304ee912818d7bd0cb4d6d99748be6306e461e8` | `audits/requirements.windows-x64.osv.md` and `.json` | 26 pins queried; one match retained |
| Intel macOS | `requirements.macos-x64.lock`, SHA-256 `452e26002247bc99a01a09428e741fbbccdb6aaca0b9b06608033f3a4bbf8f61` | `audits/requirements.macos-x64.osv.md` and `.json` | 26 pins queried; one match retained; runtime NOT RUN |
| Apple Silicon macOS | `requirements.macos-arm64.lock`, SHA-256 `234460c1fea99c8473f27dd8ba01e5f3f09ac1b4c83bc3355b486e2158e93700` | `audits/requirements.macos-arm64.osv.md` and `.json` | 26 pins queried; one match retained; runtime NOT RUN |

## Retained finding: Pillow 13.0.0

OSV returned **GHSA-rr9w-vmjp-9cg9**, alias **CVE-2026-137940**: ImageMath integer division and modulo can trigger a hardware exception for a crafted mode-`I` image and a `-1` operand. OSV marks versions through 13.0.0 as affected in the returned record; no fixed-version event was present in the audited response.

The application does not open user images and does not call `PIL.ImageMath`. Matplotlib uses Pillow for generated chart images, which is not the affected untrusted-image/ImageMath workflow. This reachability rationale does not erase the match. The pin and finding remain visible, and the audit must be refreshed when dependencies or the release tree change.

The same Pillow 13.0.0 pin returned the same single advisory on all three targets. No other queried package/version on Windows x64, Intel macOS, or Apple Silicon macOS returned an OSV match in these runs. The macOS results audit exact dependency versions only; they are not runtime, wheel-reachability, or platform verification. PyNaCl 1.6.2 is also the approved fixed version for the previously reviewed GHSA-mrfv-m5wm-5w6w / CVE-2025-69277; that historical source-set observation is not substituted for these lockfile queries.
