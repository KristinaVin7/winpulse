# WinPulse Storage 0.3.0 validation

Source: supplied `winpulse-storage-updated-preview (10).zip`, integrated into KristinaVin7/winpulse at baseline b64360d. Core Entry/scan/files/duplicates/snapshot/changes contracts retained; diagnostic CLI preserved.

## Environment and scope

Windows 11 x64 build 26300, CPython 3.14.10, Tk, pywin32 312, PyInstaller 6.22.3. Local tests use generated folders/files, never cleanup of user documents or browser profiles. Windows 10 and other Windows builds have not been manually tested. Linux tests cover the portable inventory/diagnostic subset in CI; Windows recycling is Windows-only.

## Automated checks

`python -m unittest -v` covers inventory sizes, cancellation during enumeration, limits, hardlinks, file mutation, SHA-256 duplicates, keeper mutation, exact cache roots, malformed persistent data, history deltas, protected cleanup paths, junction rejection, progress, real Tk navigation/views/themes/language, preview cancellation, safe closing, batch cancellation and footer visibility. Original WinPulse CLI tests remain included.

Local result: 42 tests ran, 41 passed and the symlink privilege test skipped. Package dependency check and Python compilation passed. The first frozen build exposed a missing dynamically imported `win32timezone`; the build now includes it explicitly, and the standalone single-file EXE passes all five frozen checks, including actual fixture recycling.

Windows recycle tests cover locked ancestor/target handles, callback veto preserving a file, real fixture recycling with a verified destination/content, and simulated Shell permanent-delete downgrade rejection. The symlink test skips when the OS denies symlink creation; a real Windows junction test passes without elevation. A simulated downgrade is not a test of every possible external Recycle Bin configuration.

The frozen package has an isolated `--self-test` path: Unicode scan, duplicates, persisted history, Tk views in both languages/themes and a generated fixture recycled while its duplicate remains. The report is distributed with the build.

## Reproducible performance measurement

10,000 files of 128 bytes in 100 subdirectories plus root; three serial scans, warm filesystem cache, identical fixture and logical-size assertions.

| Scanner | Seconds | Median |
| --- | --- | --- |
| Supplied archive | 0.2366, 0.2102, 0.2023 | 0.2102 |
| Updated scanner | 0.1524, 0.1666, 0.1606 | 0.1606 |

This establishes a local fixture improvement of about 24%; it does not predict full-disk timings. No MFT acceleration or privileged raw disk access is claimed.

## Audit and fixes

Independent review identified swallowed cancellation, Windows path/descriptor timestamp mismatch, misleading hardlink duplicate savings, nonpersistent history, reset views on language changes, ignored cleanup cancellation, unsafe closing during a batch and malformed-settings startup failure. Fixes have targeted regression checks. The tree/map/preview changes continue the supplied application rather than replacing it with demonstration data.

Cleanup is allowlisted to selected personal files or recognized temporary/cache files; protected installation/system data and all directories are denied. Identifiers and ancestor links are rechecked before operation and in the final Shell callback. Ancestors are held against replacement and file content writes are blocked during the operation. No automatic elevation, permanent-delete API, shell command construction from selected paths or remote transmission is used.

Residual limitation: Shell acts on pathnames. A hostile process with the same user's access may replace the final leaf between validation and deletion. This application does not promise a security boundary against a compromised session. Read-only scanning observes a changing filesystem; results may change while apps are running. App sizes cover observed directories, not complete application ownership.

## Visual inspection and distribution

The Russian dark-theme source window was inspected through Computer Use. Lower controls initially overflowed; the tree's requested height was reduced and a Tk geometry regression check now verifies the review button fits. Further interactive computer control was stopped by the user's Escape key. Automated Tk and frozen-package checks continue independently; complete manual visual review of all screens/resolutions is not claimed.

The build is unsigned. No external antivirus service receives the executable or private data. The portable single-file executable embeds its runtime, unpacked temporarily on startup. A ZIP adds documentation and licenses; SHA-256 checksums identify both assets. GitHub publication is prepared as a draft; a successful build is not a claim that arbitrary files are safe to remove.
