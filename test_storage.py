import os, tempfile, time, unittest
from pathlib import Path
from storage import scan, files, cleanup_candidate, validate_candidate

class StorageTests(unittest.TestCase):
    def test_sizes(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'a').write_bytes(b'123'); (p/'b').mkdir(); (p/'b'/'c').write_bytes(b'12345')
            root,errors=scan(p); self.assertEqual(root.size,8); self.assertFalse(errors)
    def test_cancel(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(InterruptedError): scan(d,lambda:True)
    def test_limit(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'a').touch()
            with self.assertRaises(RuntimeError): scan(d,limit=1)
    def test_candidate_changed(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); f=p/'a.tmp'; f.write_bytes(b'a'); old=time.time()-9*86400; os.utime(f,(old,old))
            e=next(files(scan(p)[0])); self.assertTrue(cleanup_candidate(e,p)); self.assertEqual(validate_candidate(e,p),f)
            f.write_bytes(b'changed')
            with self.assertRaises(ValueError): validate_candidate(e,p)
    def test_outside(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); f=p/'a.tmp'; f.write_bytes(b'a'); old=time.time()-9*86400; os.utime(f,(old,old))
            e=next(files(scan(p)[0])); self.assertFalse(cleanup_candidate(e,p/'other'))
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'a').write_bytes(b'a')
            try: (p/'link').symlink_to(p/'a')
            except OSError: self.skipTest('Symlink unavailable')
            root,errors=scan(p); self.assertEqual(root.size,1); self.assertEqual(len(errors),1)
    def test_hardlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'a').write_bytes(b'abc'); os.link(p/'a',p/'b'); self.assertEqual(scan(p)[0].size,3)

    def test_duplicates(self):
        from storage import duplicates
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for name,data in [('a',b'abc'),('b',b'abc'),('c',b'xyz')]:
                (p/name).write_bytes(data)
            groups=duplicates(scan(p)[0])
            self.assertEqual(len(groups),1)
            self.assertEqual({e.path.name for e in groups[0]},{'a','b'})
    def test_changed_duplicate(self):
        from storage import duplicates
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'a').write_bytes(b'abc'); (p/'b').write_bytes(b'abc')
            root=scan(p)[0]; (p/'b').write_bytes(b'changed')
            self.assertFalse(duplicates(root))
    def test_changes(self):
        from storage import changes
        self.assertEqual(dict(changes({'a':5,'b':2},{'a':8,'c':4})),{'a':3,'b':-2,'c':4})

    def test_history(self):
        from storage import History
        with tempfile.TemporaryDirectory() as d:
            p = Path(d); data = p/'data'; data.mkdir(); (data/'a').write_bytes(b'a')
            history = History(p/'history'); history.save(scan(data)[0])
            (data/'a').write_bytes(b'abcd'); history.save(scan(data)[0])
            self.assertEqual(len(history.list(data)), 2)
            self.assertEqual(dict(history.compare(data))[str(data/'a')], 3)

    def test_progress(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'a').touch(); calls=[]
            scan(d, progress=lambda count,path: calls.append(count))
            self.assertEqual(calls, [1,2])

    def test_hardlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); a=p/'a.tmp'; a.write_bytes(b'a'); old=time.time()-9*86400; os.utime(a,(old,old)); os.link(a,p/'b.tmp')
            entry=next(e for e in files(scan(p)[0]) if e.size)
            with self.assertRaises(ValueError): validate_candidate(entry,p)

    def test_duplicates_exclude_multilink_files(self):
        from storage import duplicates
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); a=p/'a'; a.write_bytes(b'abc'); os.link(a,p/'link')
            (p/'independent').write_bytes(b'abc')
            self.assertEqual(duplicates(scan(p)[0]),[])
    def test_cancel_during_enumeration(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'a').touch()
            calls=iter([False, True])
            with self.assertRaises(InterruptedError):
                scan(d, stop=lambda: next(calls, True))

    def test_cache_exact_location(self):
        from unittest.mock import patch
        from storage import candidate_kind
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'LOCALAPPDATA': d}):
            p=Path(d)
            valid=p/'Google/Chrome/User Data/Default/Cache/data'; valid.parent.mkdir(parents=True); valid.write_bytes(b'a')
            invalid=p/'SomeApp/Cache/data'; invalid.parent.mkdir(parents=True); invalid.write_bytes(b'a')
            entries={e.path:e for e in files(scan(p)[0])}
            self.assertEqual(candidate_kind(entries[valid],p/'temp'), 'Browser cache')
            self.assertIsNone(candidate_kind(entries[invalid],p/'temp'))

    def test_changed_duplicate_keeper(self):
        from storage import duplicates, validate_duplicate_selection
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'a').write_bytes(b'abc'); (p/'b').write_bytes(b'abc')
            group=duplicates(scan(p)[0])[0]
            validate_duplicate_selection([group[0]], [group])
            group[1].path.write_bytes(b'changed')
            with self.assertRaises(ValueError): validate_duplicate_selection([group[0]], [group])

    def test_corrupt_history_shape(self):
        from storage import History
        with tempfile.TemporaryDirectory() as d:
            history=History(d); history._path(d).write_text('[null, {}, {"snapshot": []}]')
            self.assertEqual(history.list(d), [])
            self.assertEqual(history.compare(d), [])

    def test_protected_cleanup(self):
        from unittest.mock import patch
        from storage import validate_cleanup
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'ProgramFiles':d}):
            p=Path(d); f=p/'a.tmp'; f.write_bytes(b'a'); old=time.time()-9*86400; os.utime(f,(old,old))
            with self.assertRaises(ValueError): validate_cleanup(next(files(scan(p)[0])),p)

    @unittest.skipUnless(os.name == 'nt', 'Windows recycle batch')
    def test_recycle_cancel_between_files(self):
        from unittest.mock import patch
        from storage import recycle_entries
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for name in ('a.tmp','b.tmp'):
                f=p/name; f.write_bytes(b'fixture'); old=time.time()-9*86400; os.utime(f,(old,old))
            entries=list(files(scan(p)[0])); done=[]
            with patch('windows_recycle.recycle_file', side_effect=lambda path, validate: done.append(path)):
                result=recycle_entries(entries,p,stop=lambda:bool(done))
            self.assertEqual(len(result['recycled']),1)
            self.assertTrue(result['cancelled'])
            self.assertTrue(all(e.path.exists() for e in entries))

    @unittest.skipUnless(os.name == 'nt', 'Windows junction')
    def test_junction_skipped_and_cleanup_rejected(self):
        import _winapi
        from storage import validate_cleanup
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); source=p/'source'; source.mkdir(); outside=p/'outside'; outside.mkdir()
            target=outside/'old.tmp'; target.write_bytes(b'outside')
            old=time.time()-9*86400; os.utime(target,(old,old))
            link=source/'junction'; _winapi.CreateJunction(str(outside),str(link))
            root,errors=scan(source)
            self.assertEqual(root.size,0)
            self.assertIn(str(link),errors)
            # Even a manually supplied inventory entry cannot bypass ancestry.
            from storage import Entry,identity
            entry=Entry(link/'old.tmp',size=7,modified=old,identity=identity(target.stat()))
            with self.assertRaises(ValueError): validate_cleanup(entry,source)
            self.assertEqual(target.read_bytes(),b'outside')
