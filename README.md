# WinPulse Storage 0.3.0

Windows disk-space explorer, continued from the supplied updated Storage preview and integrated into the existing WinPulse repository. Russian/English interfaces, light/dark themes. No administrator access, cloud service or telemetry.

## Portable Windows version / Портативная версия

Open the single portable `WinPulse-Storage.exe`, or extract the ZIP with documentation. Windows 10/11 x64; Python does not need to be installed. The application is unsigned. Runtime files are unpacked into a temporary directory automatically on startup.

Запустите единственный портативный `WinPulse-Storage.exe` либо распакуйте ZIP с документацией. Windows 10/11 x64; установка Python не нужна. Программа не имеет цифровой подписи. При запуске служебные файлы автоматически распаковываются во временную папку.

Choose a disk or folder and scan. Click map tiles or double-click folders to navigate; ↑ goes up. Tree arrows expand nested folders. Huge directories load 400 rows at a time; double-click “show more” to continue. Ctrl/Shift selects multiple files; Ctrl+A selects loaded rows; Ctrl+C copies paths. Folder filtering searches immediate children; file views search the scanned inventory. Large-file and cleanup views display up to 2,000 files.

Выберите диск или папку и нажмите «Сканировать». Блоки карты и двойной щелчок по папке открывают её; ↑ возвращает вверх. Стрелки раскрывают дерево. Ctrl/Shift — выбор нескольких файлов. Очистка начинается только после выбора файлов, предпросмотра и нажатия «Переместить в корзину».

## Features

- Cancellable background `scandir` scan, iterative traversal, bounded inventory, throttled progress and a lazy tree. Hard links are counted once. Junctions, symlinks and other reparse points are skipped; inaccessible paths are counted.
- Interactive proportional space map, folder navigation, largest files, modification-age view and SHA-256 duplicates. Hardlinked files are excluded from duplicate groups; cleanup requires an unchanged surviving copy.
- Exact Chrome/Edge profile Cache and Code Cache, Firefox cache2 entries, and `.tmp`/`.temp` files older than seven days in the user's temporary directory. These are review candidates, never automatic deletion rules. Other application caches are not guessed.
- Persistent local scan history (100 summaries per location), with immediate-child size differences between the latest two scans.
- Observed app sizes: matched registry installation locations and immediate AppData application folders. These are measured portions **within the selected scan**, not every component of an application. Shared AppData folders may contain several apps; do not sum overlapping rows.
- Settings and history under `%LOCALAPPDATA%/WinPulse`. History stores paths and sizes locally; review it before sharing the data folder.

## Cleanup safeguards

Only explicitly selected **regular files** may be recycled. Directories, changed files, links, multi-link files, Windows/Program Files/ProgramData files and arbitrary AppData files are refused. Personal Documents, Downloads, Desktop, Pictures, Videos and Music files are eligible for manual review; recognized caches and aged temporary files are also eligible. Redirected personal folders outside standard locations can be scanned but may be refused for cleanup.

Cleanup is local-fixed-drive-only. Windows `IFileOperation` with `RECYCLEONDELETE` aborts when Shell does not permit recycling. There is **no permanent-delete fallback**. Success requires an existing Recycle Bin destination. Network/device paths, alternate streams, trailing dots/spaces and paths of 260+ characters are refused for cleanup. Scanning supports longer paths where the OS allows them.

Before each operation and inside Shell's final callback, eligibility, file identity and duplicate keepers are checked again. Parent handles prevent ancestor rename/replacement and a file handle prevents content writes. Close browsers before cleaning caches. Locked/changed files are reported as failures. Cancel stops the batch between files and vetoes operations not yet past the final callback; closing waits for the current operation to finish safely.

Shell recycling is path-based. A hostile process with the same user's access could still replace a leaf name during the final race window; this is not a security boundary against a compromised session. The scanner is a changing-filesystem snapshot, not a transactional backup. Old/large does not mean unwanted. Recover through Windows Recycle Bin. Recycling alone does not immediately free space; emptying the bin remains a separate user action outside this app.

## Sizes and speed

Sizes are logical lengths, **not allocated blocks**. Compression, sparse files, hard links and inaccessible data affect comparisons to volume totals. The desktop stops at one million entries rather than presenting silently truncated results; select a smaller folder if needed. No raw MFT access or elevation is used.

A local generated fixture with 10,000 files (1.28 MB) and 101 directories took a median 0.161 s across three warm-cache scans, versus 0.210 s in the supplied archive. This is a Windows 11 fixture measurement, not a whole-drive speed guarantee. See VALIDATION.md.

## Source and build

Python 3.11+ with Tkinter. For Windows cleanup install the desktop extra:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[desktop]'
.\.venv\Scripts\python.exe storage_ui.py
.\.venv\Scripts\python.exe -m unittest -v
.\build.ps1 -Python .\.venv\Scripts\python.exe
```

Build dependencies are pinned in requirements-build.txt; the validated build uses Python 3.14.10 x64. build.ps1 tests before creating a portable folder, ZIP and SHA-256 checksum. The release workflow repeats this on Windows, checks the frozen EXE with generated files, and prepares a **draft** GitHub release. Public publication is a separate action.

`--self-test REPORT.json` creates isolated fixtures and checks Unicode scanning, duplicates, history, Tk views and actual recycling of one generated fixture while retaining its duplicate. It never cleans user files. `--path PATH --scan` opens and scans a specific folder.

## Original diagnostic CLI

The original read-only resource diagnostics are preserved:

```powershell
winpulse --seconds 3 --samples 3 --events --output report.json
```

CPU, memory, disk activity, startup counts and optional Windows event summaries are diagnostic hints, not proof of a root cause. Process names require `--process-names`. Review reports before sharing.
