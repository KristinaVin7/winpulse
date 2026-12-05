"""Exercise real Tk widgets and workers against isolated fixtures."""
import os
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from storage_ui import StorageApp, human


@unittest.skipUnless(os.name == 'nt' or os.environ.get('DISPLAY'), 'Desktop display required')
class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'LOCALAPPDATA': self.temp.name})
        self.env.start()
        self.folder = Path(self.temp.name) / 'data'
        self.folder.mkdir()
        (self.folder / 'nested').mkdir()
        (self.folder / 'nested' / 'a.txt').write_bytes(b'hello')
        (self.folder / 'b.txt').write_bytes(b'hello')
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = StorageApp(self.root)
        self.app.path.set(str(self.folder))

    def tearDown(self):
        self.app.close()
        self.env.stop()
        self.temp.cleanup()

    def wait(self):
        deadline = time.monotonic() + 10
        while self.app.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertFalse(self.app.busy, 'worker did not finish')

    def test_scan_navigation_views_and_settings(self):
        self.app.start(); self.wait()
        self.assertEqual(self.app.data.size, 10)
        self.assertEqual(len(self.app.all_files), 2)
        nested = next(e for e in self.app.data.children if e.directory)
        self.app.navigate(nested)
        self.assertEqual(self.app.current.path, nested.path)
        self.assertEqual(len(self.app.nodes), 1)
        self.app.up(); self.assertEqual(self.app.current, self.app.data)
        self.app.set_mode('large')
        before = self.app.path.get()
        self.app.language(); self.app.theme()
        self.assertEqual(self.app.mode.get(), 'large')
        self.assertEqual(self.app.path.get(), before)
        self.assertEqual(len(self.app.nodes), 2)
        self.app.find_duplicates(); self.wait()
        self.assertEqual(len(self.app.groups), 1)
        self.assertEqual(self.app.mode.get(), 'duplicates')
        self.app.set_mode('history')
        self.assertEqual(len(self.app.tree.get_children()), 1)
        self.assertTrue(self.app.settings_path.is_file())

    def test_history_second_scan(self):
        self.app.start(); self.wait()
        (self.folder / 'b.txt').write_bytes(b'hello world')
        self.app.start(); self.wait()
        self.assertEqual(dict(self.app.delta)[str(self.folder / 'b.txt')], 6)
        self.app.set_mode('history')
        self.assertGreaterEqual(len(self.app.tree.get_children()), 3)

    def test_preview_cancel_preserves_file(self):
        old = self.folder / 'old.tmp'; old.write_bytes(b'fixture')
        stamp = time.time() - 9 * 86400; os.utime(old, (stamp, stamp))
        self.app.temp = self.folder
        self.app.start(); self.wait()
        self.app.set_mode('cache')
        self.app.tree.selection_set(next(iter(self.app.nodes)))
        self.app.review()
        dialogs = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)]
        self.assertEqual(len(dialogs), 1)
        dialogs[0].destroy()
        self.assertEqual(old.read_bytes(), b'fixture')

    def test_units(self):
        self.assertEqual(human(-1024), '-1.0 KiB')

    def test_corrupt_settings_shape(self):
        self.app.close()
        self.app.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.app.settings_path.write_text('[]', encoding='utf-8')
        self.root = tk.Tk(); self.root.withdraw(); self.app = StorageApp(self.root)
        self.assertTrue(self.app.ru)

    def test_close_waits_for_recycle(self):
        self.app.operation = 'recycled'; self.app.busy = True
        self.app.close()
        self.assertTrue(self.app.close_requested)
        self.assertTrue(self.app.cancel.is_set())
        self.assertTrue(self.root.winfo_exists())
        self.app.busy = False

    def test_footer_fits_default_window(self):
        self.root.deiconify(); self.root.update_idletasks()
        self.assertLess(self.app.preview_button.winfo_rooty() + self.app.preview_button.winfo_height(),
                        self.root.winfo_rooty() + self.root.winfo_height())



if __name__ == '__main__':
    unittest.main()
