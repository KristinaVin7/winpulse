# WinPulse Storage 0.3.0

Continues the existing Storage preview with a complete Windows desktop workflow.

- Russian/English UI, light/dark themes and saved preferences.
- Folder/drive selection, cancellable scanning, interactive map and lazy folder tree.
- Large/old files, exact browser cache candidates and SHA-256 duplicate groups.
- Persistent scan summaries and size changes across restarts.
- Observed application install/data-folder sizes within the selected scan.
- Cleanup preview and recycle-only batches with identity, path, keeper and Shell callback checks; cancellation and safe closing.
- Fixed swallowed scan cancellation and Windows file-identity inconsistencies that broke duplicates.
- Portable Windows 10/11 x64 package, pinned build requirements, automated tests and frozen-package checks.

Run the single portable WinPulse-Storage.exe or extract the ZIP with documentation. Python installation is not needed. This build is unsigned; bundled runtime files are unpacked into a temporary directory on startup.

Limits: logical rather than allocated sizes; no MFT scan; one million inventory entries; browser caches explicitly recognized, not universal; app usage partial within the chosen scan; Shell pathname operations cannot exclude a hostile same-user leaf-replacement race. See README and VALIDATION for scope and evidence. Recycle Bin cleanup is left to the user.

This release is prepared as a draft for review before public publication.
