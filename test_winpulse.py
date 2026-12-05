import unittest
from winpulse import assess,collect

class Tests(unittest.TestCase):
    def test_idle(self): self.assertEqual(assess(20,30,40),[])
    def test_pressure(self): self.assertEqual([x['metric'] for x in assess(85,90,90)],['cpu','memory','storage'])
    def test_missing_optional(self): self.assertEqual(assess(1,2,3,None),[])
    def test_sample(self):
        data=collect(.2)
        self.assertIn('cpu_percent',data)
        self.assertTrue(all('name' not in p for p in data['top_cpu']))
    def test_invalid_duration(self):
        with self.assertRaises(ValueError):collect(0)

    def test_device_activity(self):
        from types import SimpleNamespace
        from winpulse import disk_activity
        before={'a':SimpleNamespace(busy_time=1000),'b':SimpleNamespace(busy_time=100)}
        after={'a':SimpleNamespace(busy_time=1500),'b':SimpleNamespace(busy_time=300)}
        self.assertEqual(disk_activity(before,after,1),[50,20])
    def test_counter_reset(self):
        from types import SimpleNamespace
        from winpulse import disk_activity
        self.assertEqual(disk_activity({'a':SimpleNamespace(busy_time=100)},{'a':SimpleNamespace(busy_time=0)},1),[])
    def test_paging(self):
        self.assertIn('paging',[x['metric'] for x in assess(30,90,40,20,15)])
    def test_comparison(self):
        from winpulse import compare
        r=compare([{'memory_percent':20},{'memory_percent':30}]);self.assertEqual(r['metrics']['memory_percent']['change'],10)
    def test_windows_unsupported(self):
        from unittest.mock import patch
        from winpulse import event_summary,startup_summary,windows_disk_activity
        with patch('winpulse.platform.system',return_value='Linux'):
            self.assertEqual(event_summary()['status'],'unsupported'); self.assertEqual(startup_summary()['status'],'unsupported'); self.assertEqual(windows_disk_activity(),[])
