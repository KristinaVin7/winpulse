"""Read-only filesystem inventory and conservative Windows recycle operations."""
import os
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path

@dataclass
class Entry:
    path: Path
    size: int = 0
    directory: bool = False
    modified: float = 0
    identity: tuple = ()
    children: list = field(default_factory=list)


def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


def identity(info):
    # Windows path-stat and descriptor-stat expose different legacy ctime values.
    # Birth time is stable across both APIs; mtime still detects content changes.
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, getattr(info, 'st_birthtime_ns', info.st_ctime_ns))


def scan(root, stop=lambda: False, limit=500_000, progress=None):
    root = Path(os.path.abspath(root))
    for p in (root, *root.parents):
        if linked(p.lstat()):
            raise ValueError('Linked scan roots are not supported')
    errors, seen = [], set()
    count = 0
    last_progress = 0.0
    result = None
    stack = [(root, None, None)]
    directories = []
    while stack:
        if stop():
            raise InterruptedError('Scan cancelled')
        path, parent, cached = stack.pop()
        count += 1
        if count > limit:
            raise RuntimeError('Entry limit reached; choose a smaller folder')
        if progress and (count == 1 or count % 256 == 0 or time.monotonic() - last_progress >= 0.1):
            progress(count, path)
            last_progress = time.monotonic()
        try:
            info = cached if cached is not None else path.lstat()
            if linked(info):
                errors.append(str(path))
                continue
            directory = stat.S_ISDIR(info.st_mode)
            if not directory and not stat.S_ISREG(info.st_mode):
                continue
            node = Entry(path, directory=directory, modified=info.st_mtime, identity=identity(info))
            if parent is None:
                result = node
            else:
                parent.children.append(node)
            if directory:
                directories.append(node)
                with os.scandir(path) as entries:
                    for item in entries:
                        if stop():
                            raise InterruptedError('Scan cancelled')
                        if count + len(stack) >= limit:
                            raise RuntimeError('Entry limit reached; choose a smaller folder')
                        try:
                            stack.append((Path(item.path), node, (os.stat(item.path, follow_symlinks=False) if os.name == 'nt' else item.stat(follow_symlinks=False))))
                        except OSError:
                            errors.append(item.path)
            else:
                key = (info.st_dev, info.st_ino)
                node.size = info.st_size if info.st_nlink <= 1 or key not in seen else 0
                seen.add(key)
        except InterruptedError:
            raise
        except OSError:
            errors.append(str(path))
    for node in reversed(directories):
        node.size = sum(child.size for child in node.children)
        node.children.sort(key=lambda e: e.size, reverse=True)
    if result is None:
        raise OSError('Cannot scan root')
    if progress:
        progress(count, root)
    return result, errors


def files(node):
    pending = [node]
    while pending:
        current = pending.pop()
        if current.directory:
            pending.extend(reversed(current.children))
        else:
            yield current


def cleanup_candidate(entry, temp_root, now=None):
    if entry.directory or not entry.identity or entry.size <= 0:
        return False
    try:
        entry.path.relative_to(temp_root)
    except ValueError:
        return False
    return entry.path.suffix.lower() in {'.tmp', '.temp'} and (now or time.time()) - entry.modified > 7 * 86400


def validate_candidate(entry, temp_root):
    if not cleanup_candidate(entry, temp_root):
        raise ValueError('Not an eligible temporary file')
    for p in (entry.path, *entry.path.parents):
        info = p.lstat()
        if linked(info):
            raise ValueError('Reparse point or symbolic link')
    info = entry.path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or identity(info) != entry.identity:
        raise ValueError('File changed since scan or has multiple links')
    return entry.path


def open_candidate(entry, temp_root):
    """Reveal a revalidated candidate; never delete from this process."""
    if os.name != 'nt':
        raise RuntimeError('Explorer is available only on Windows')
    import subprocess
    path = validate_candidate(entry, temp_root)
    explorer = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'explorer.exe'
    subprocess.Popen([str(explorer), '/select,', str(path)])


def duplicates(root, stop=lambda: False):
    """Group independent regular files by size and SHA-256; skip changed files."""
    import hashlib
    from collections import defaultdict
    sizes = defaultdict(list)
    for entry in files(root):
        if entry.size > 0:
            sizes[entry.size].append(entry)
    groups = []
    for entries in sizes.values():
        if len(entries) < 2:
            continue
        hashes = defaultdict(list)
        for entry in entries:
            if stop():
                raise InterruptedError('Cancelled')
            try:
                if any(linked(p.lstat()) for p in (entry.path, *entry.path.parents)):
                    continue
                info = entry.path.lstat()
                if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode) or identity(info) != entry.identity:
                    continue
                digest = hashlib.sha256()
                with entry.path.open('rb') as stream:
                    if identity(os.fstat(stream.fileno())) != entry.identity:
                        continue
                    while chunk := stream.read(1024 * 1024):
                        if stop():
                            raise InterruptedError('Cancelled')
                        digest.update(chunk)
                    if identity(os.fstat(stream.fileno())) != entry.identity:
                        continue
                hashes[digest.hexdigest()].append(entry)
            except InterruptedError:
                raise
            except OSError:
                continue
        groups.extend(group for group in hashes.values() if len(group) > 1)
    return sorted(groups, key=lambda g: g[0].size * (len(g)-1), reverse=True)


def snapshot(root):
    return {str(e.path): e.size for e in root.children}


def changes(previous, current):
    return sorted(((p, current.get(p, 0)-previous.get(p, 0))
                   for p in previous.keys() | current.keys()), key=lambda x: abs(x[1]), reverse=True)


class History:
    """Atomic local scan summaries; no file contents are persisted."""
    def __init__(self, directory=None):
        self.directory = Path(directory) if directory else Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'WinPulse' / 'history'

    def _path(self, root_path):
        import hashlib
        key = os.path.normcase(os.path.abspath(root_path))
        return self.directory / (hashlib.sha256(key.encode()).hexdigest() + '.json')

    def list(self, root_path):
        import json
        try:
            records = json.loads(self._path(root_path).read_text(encoding='utf-8'))
            return [r for r in records if isinstance(r, dict) and isinstance(r.get('time'), (int, float)) and isinstance(r.get('total'), int) and isinstance(r.get('root'), str) and isinstance(r.get('snapshot'), dict) and all(isinstance(k, str) and isinstance(v, int) for k, v in r['snapshot'].items())] if isinstance(records, list) else []
        except (OSError, ValueError):
            return []

    def save(self, root):
        import json, tempfile
        record = {'time': time.time(), 'root': str(root.path), 'total': root.size, 'snapshot': snapshot(root)}
        records = [record, *self.list(root.path)][:100]
        self.directory.mkdir(parents=True, exist_ok=True)
        target = self._path(root.path)
        fd, temporary = tempfile.mkstemp(dir=self.directory, suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(records, stream)
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return record

    def compare(self, root_path):
        records = self.list(root_path)
        return changes(records[1]['snapshot'], records[0]['snapshot']) if len(records) >= 2 else []

def validate_cleanup(entry, temp_root):
    """Revalidate an explicit user selection, blocking installed/system locations."""
    path = Path(os.path.abspath(entry.path))
    for ancestor in (path, *path.parents):
        if linked(ancestor.lstat()):
            raise ValueError('Reparse point or symbolic link')
    info = path.lstat()
    if entry.directory or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or identity(info) != entry.identity:
        raise ValueError('File changed, is not regular, or has multiple links')
    protected = [os.environ.get(k) for k in ('SystemRoot', 'ProgramFiles', 'ProgramFiles(x86)', 'ProgramData')]
    for folder in filter(None, protected):
        if path.is_relative_to(Path(folder)):
            raise ValueError('System and installed application files are protected')
    home = Path.home()
    allowed = [home / name for name in ('Documents', 'Downloads', 'Desktop', 'Pictures', 'Videos', 'Music')]
    if not candidate_kind(entry, Path(temp_root)) and not any(path.is_relative_to(folder) for folder in allowed):
        raise ValueError('Select a personal document or an eligible temporary file')
    return path


def recycle_entries(entries, temp_root, groups=(), stop=lambda: False):
    """Recycle through modern IFileOperation only; never use legacy fallback."""
    if os.name != 'nt':
        raise RuntimeError('Recycle is supported only on Windows')
    import ctypes
    import sys
    if sys.getwindowsversion().major < 10:
        raise RuntimeError('Recycle requires Windows 10 or later')
    import pythoncom
    from windows_recycle import recycle_file
    entries = list(entries)
    groups = tuple(tuple(group) for group in groups)
    validate_duplicate_selection(entries, groups)
    paths = [(entry, validate_cleanup(entry, temp_root)) for entry in entries]
    for _, path in paths:
        if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 3:
            raise ValueError('Recycle requires a local fixed drive')
    result = {'recycled': [], 'failed': [], 'cancelled': False}
    pythoncom.CoInitialize()
    try:
        for entry, path in paths:
            if stop():
                result['cancelled'] = True
                break
            try:
                validate_duplicate_selection(entries, groups)
                validate_cleanup(entry, temp_root)
                def recheck():
                    if stop(): raise InterruptedError('Cleanup cancelled')
                    validate_cleanup(entry, temp_root)
                    validate_duplicate_selection(entries, groups)
                recycle_file(path, recheck)
                result['recycled'].append(str(path))
            except Exception as error:
                result['failed'].append((str(path), str(error)))
    finally:
        pythoncom.CoUninitialize()
    return result

def app_usage(root):
    """Observed directory sizes only; registry estimates are never counted."""
    locations = {}
    if os.name == 'nt':
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
                try:
                    with winreg.OpenKey(hive, r'Software\Microsoft\Windows\CurrentVersion\Uninstall', 0, winreg.KEY_READ | view) as key:
                        for index in range(winreg.QueryInfoKey(key)[0]):
                            try:
                                with winreg.OpenKey(key, winreg.EnumKey(key, index)) as app:
                                    location = winreg.QueryValueEx(app, 'InstallLocation')[0]
                                    name = winreg.QueryValueEx(app, 'DisplayName')[0]
                                    if isinstance(location, str) and isinstance(name, str) and location and Path(location).is_absolute():
                                        locations[os.path.normcase(os.path.abspath(location))] = (name, 'install')
                            except OSError:
                                pass
                except OSError:
                    pass
    appdata = [Path(p) for p in (os.environ.get('LOCALAPPDATA'), os.environ.get('APPDATA')) if p]
    result, pending = [], [root]
    while pending:
        node = pending.pop()
        if not node.directory:
            continue
        key = os.path.normcase(os.path.abspath(node.path))
        if key in locations:
            name, source = locations[key]
            result.append(dict(name=name, path=str(node.path), size=node.size, source=source))
        elif any(node.path.parent == base for base in appdata):
            result.append(dict(name=node.path.name, path=str(node.path), size=node.size, source='data'))
        pending.extend(node.children)
    return sorted(result, key=lambda row: row['size'], reverse=True)


def candidate_kind(entry, temp_root, now=None):
    if entry.directory or entry.size <= 0 or not entry.identity:
        return None
    if cleanup_candidate(entry, temp_root, now):
        return 'Old temporary file'
    local = os.environ.get('LOCALAPPDATA')
    if not local:
        return None
    path = Path(os.path.abspath(entry.path))
    base = Path(local)
    for vendor in ('Google/Chrome', 'Microsoft/Edge'):
        profiles = base / vendor / 'User Data'
        try:
            parts = path.relative_to(profiles).parts
        except ValueError:
            continue
        if len(parts) >= 3 and (parts[0] == 'Default' or (parts[0].startswith('Profile ') and parts[0][8:].isdigit())) and parts[1] in ('Cache', 'Code Cache'):
            return 'Browser cache'
    try:
        parts = path.relative_to(base / 'Mozilla/Firefox/Profiles').parts
        if len(parts) >= 4 and parts[0] and parts[1:3] == ('cache2', 'entries'):
            return 'Browser cache'
    except ValueError:
        pass
    return None


def validate_duplicate_selection(entries, groups):
    selected = {os.path.normcase(os.path.abspath(e.path)) for e in entries}
    for group in groups:
        if not any(os.path.normcase(os.path.abspath(e.path)) in selected for e in group):
            continue
        keeper = False
        for entry in group:
            if os.path.normcase(os.path.abspath(entry.path)) in selected:
                continue
            try:
                info = entry.path.lstat()
                if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and identity(info) == entry.identity and not any(linked(p.lstat()) for p in (entry.path, *entry.path.parents)):
                    keeper = True
                    break
            except OSError:
                pass
        if not keeper:
            raise ValueError('Keep at least one unchanged regular copy in every duplicate group')
