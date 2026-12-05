import os
import tempfile
import unittest
from pathlib import Path
from windows_recycle import pinned_ancestors, recycle_file

@unittest.skipUnless(os.name == 'nt', 'Windows only')
class WindowsRecycleTests(unittest.TestCase):
    def test_pins_ancestor_and_blocks_target_write(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory) / 'nested'
            parent.mkdir()
            target = parent / 'fixture.txt'
            target.write_text('fixture')
            with pinned_ancestors(target):
                with self.assertRaises(OSError):
                    parent.rename(parent.with_name('renamed'))
                with self.assertRaises(OSError):
                    target.write_text('changed')
            target.write_text('unlocked')
            parent.rename(parent.with_name('renamed'))

    def test_callback_veto_preserves_fixture(self):
        import pythoncom
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'veto-fixture.txt'
            target.write_text('must survive')
            calls = []
            def validate():
                calls.append(True)
                if len(calls) > 1:
                    raise ValueError('test veto')
            pythoncom.CoInitialize()
            try:
                with self.assertRaises(Exception):
                    recycle_file(target, validate)
            finally:
                pythoncom.CoUninitialize()
            self.assertGreaterEqual(len(calls), 2)
            self.assertEqual(target.read_text(), 'must survive')

    def test_recycles_only_generated_fixture(self):
        import pythoncom
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'WinPulse-generated-recycle-fixture.txt'
            target.write_text('WinPulse recycle integration fixture; safe to discard.')
            pythoncom.CoInitialize()
            try:
                destination = recycle_file(target, lambda: None)
            finally:
                pythoncom.CoUninitialize()
            self.assertFalse(target.exists())
            self.assertTrue(Path(destination).is_file())
            self.assertEqual(Path(destination).read_text(), 'WinPulse recycle integration fixture; safe to discard.')

    def test_shell_permanent_delete_downgrade_is_vetoed(self):
        import pythoncom
        from win32com.server.exception import COMException
        from unittest.mock import patch
        class NoRecycleOperation:
            def SetOperationFlags(self, flags): self.flags=flags
            def DeleteItem(self, item, sink): self.item,self.sink=item,sink
            def PerformOperations(self):
                # Simulate Shell reporting that it cannot use the Recycle Bin.
                pythoncom.UnwrapObject(self.sink).PreDeleteItem(0, self.item)
                raise AssertionError('The callback allowed permanent deletion')
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'downgrade-fixture.txt'; target.write_text('must survive')
            pythoncom.CoInitialize()
            try:
                with patch('pythoncom.CoCreateInstance', return_value=NoRecycleOperation()):
                    with self.assertRaises(COMException): recycle_file(target, lambda:None)
            finally: pythoncom.CoUninitialize()
            self.assertEqual(target.read_text(),'must survive')

if __name__ == '__main__':
    unittest.main()
