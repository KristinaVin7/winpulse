"""Conservative Windows recycle operation. No permanent-delete fallback.

Ancestor handles prevent directory replacement while Shell resolves the path.
Shell deletion is pathname based: a hostile process can still rename/replace the
leaf between final validation and Shell's operation. This is not a security
boundary against another process running as the same user.
"""
from contextlib import contextmanager
from pathlib import Path
import os

# Documented IFileOperation and transfer-source flags.
FOF_SILENT = 0x0004
FOF_NOERRORUI = 0x0400
FOF_WANTNUKEWARNING = 0x4000
FOFX_RECYCLEONDELETE = 0x00080000
FOFX_EARLYFAILURE = 0x00100000
FOFX_ADDUNDORECORD = 0x20000000
TSF_DELETE_RECYCLE_IF_POSSIBLE = 0x00000080
FLAGS = (FOF_SILENT | FOF_NOERRORUI | FOF_WANTNUKEWARNING |
         FOFX_RECYCLEONDELETE | FOFX_EARLYFAILURE | FOFX_ADDUNDORECORD)


@contextmanager
def pinned_ancestors(path):
    """Deny ancestor rename/delete and target writes for this operation."""
    if os.name != 'nt':
        raise RuntimeError('Recycle is supported only on Windows')
    import win32file
    import win32con
    handles = []
    try:
        # Acquire from volume root towards leaf; never follow reparse points.
        for directory in reversed(Path(path).parents):
            handle = win32file.CreateFile(
                str(directory), 0,
                win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE,
                None, win32con.OPEN_EXISTING,
                win32con.FILE_FLAG_BACKUP_SEMANTICS | 0x00200000,
                None)
            handles.append(handle)
            attrs = win32file.GetFileInformationByHandle(handle)[0]
            if attrs & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError('Reparse point ancestor')
        # DELETE sharing is necessary for Shell recycling. Denying WRITE prevents
        # concurrently changing file contents, but cannot prevent leaf renames.
        handle = win32file.CreateFile(
            str(path), win32con.GENERIC_READ,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_DELETE,
            None, win32con.OPEN_EXISTING,
            0x00200000, None)
        handles.append(handle)
        attrs = win32file.GetFileInformationByHandle(handle)[0]
        if attrs & (win32con.FILE_ATTRIBUTE_REPARSE_POINT | win32con.FILE_ATTRIBUTE_DIRECTORY):
            raise ValueError('Target is not an ordinary file')
        yield
    finally:
        for handle in reversed(handles):
            handle.Close()


def recycle_file(path, validate):
    """Recycle one file, checking eligibility immediately before Shell acts.

    validate is a callable which raises on changed or ineligible input.
    Caller initializes COM on this thread. Errors and cancellations are failures.
    """
    if os.name != 'nt':
        raise RuntimeError('Recycle is supported only on Windows')
    path = Path(path)
    raw = str(path)
    if (not path.is_absolute() or raw.startswith('\\\\') or len(raw) >= 260
            or ':' in raw[2:] or any(part.endswith((' ', '.')) for part in path.parts[1:])):
        raise ValueError('Recycle requires a standard absolute local file path shorter than 260 characters')
    import ctypes
    if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 3:
        raise ValueError('Recycle requires a local fixed drive')
    import pythoncom
    from win32com.shell import shell, shellcon
    from win32com.server.policy import DesignatedWrapPolicy
    from win32com.server.exception import COMException

    class Sink(DesignatedWrapPolicy):
        _com_interfaces_ = [shell.IID_IFileOperationProgressSink]
        _public_methods_ = ['StartOperations', 'FinishOperations',
            'PreRenameItem', 'PostRenameItem', 'PreMoveItem', 'PostMoveItem',
            'PreCopyItem', 'PostCopyItem', 'PreDeleteItem', 'PostDeleteItem',
            'PreNewItem', 'PostNewItem', 'UpdateProgress', 'ResetTimer',
            'PauseTimer', 'ResumeTimer']

        def __init__(self):
            self._wrap_(self)
            self.completed = False
            self.destination = None
            self.error = None

        def PreDeleteItem(self, flags, item):
            try:
                if not flags & TSF_DELETE_RECYCLE_IF_POSSIBLE:
                    raise ValueError('Shell cannot recycle this file')
                validate()
            except Exception as error:
                self.error = str(error)
                # Returning HRESULT as a Python value does not reliably abort a
                # wrapped COM callback; raise so it becomes an HRESULT failure.
                raise COMException(desc=self.error, scode=-2147467259)

        def PostDeleteItem(self, flags, item, hr_delete, newly_created):
            if hr_delete < 0 or hr_delete & 0x80000000:
                self.error = 'Shell recycle failed (HRESULT %s)' % hr_delete
            elif not newly_created:
                self.error = 'Shell did not confirm a Recycle Bin destination'
            else:
                self.destination = newly_created.GetDisplayName(shellcon.SIGDN_FILESYSPATH)
                self.completed = bool(self.destination) and os.path.isfile(self.destination)

        def StartOperations(self): pass
        def FinishOperations(self, result): pass
        def PreRenameItem(self, *args): pass
        def PostRenameItem(self, *args): pass
        def PreMoveItem(self, *args): pass
        def PostMoveItem(self, *args): pass
        def PreCopyItem(self, *args): pass
        def PostCopyItem(self, *args): pass
        def PreNewItem(self, *args): pass
        def PostNewItem(self, *args): pass
        def UpdateProgress(self, *args): pass
        def ResetTimer(self): pass
        def PauseTimer(self): pass
        def ResumeTimer(self): pass

    with pinned_ancestors(path):
        validate()
        sink = Sink()
        wrapped = pythoncom.WrapObject(sink, shell.IID_IFileOperationProgressSink)
        operation = pythoncom.CoCreateInstance(shell.CLSID_FileOperation, None,
            pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IFileOperation)
        operation.SetOperationFlags(FLAGS)
        item = shell.SHCreateItemFromParsingName(str(path), None, shell.IID_IShellItem)
        operation.DeleteItem(item, wrapped)
        result = operation.PerformOperations()
        if result or operation.GetAnyOperationsAborted() or sink.error or not sink.completed:
            raise OSError(sink.error or 'Recycle operation cancelled or not confirmed')
        return sink.destination
