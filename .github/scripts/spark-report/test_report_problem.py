"""The shared GUI wrapper (files/spark-common/report_problem.py), run against a fake helper."""

import importlib.util
import os
import stat
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', '..', '..', 'files', 'spark-common', 'report_problem.py')


def load(helper: str):
    os.environ['SPARK_REPORT_HELPER'] = helper
    spec = importlib.util.spec_from_file_location('report_problem_under_test', SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake(directory: str, body: str) -> str:
    path = os.path.join(directory, 'helper')
    with open(path, 'w') as fh:
        fh.write('#!/bin/sh\n' + body + '\n')
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return path


class WrapperTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='report-problem-')

    def test_missing_helper(self):
        mod = load(os.path.join(self.dir, 'nope'))
        self.assertFalse(mod.available())
        with self.assertRaises(RuntimeError):
            mod.make_report()

    def test_json_comes_back(self):
        mod = load(fake(self.dir, 'echo \'{"file": "/tmp/r.txt", "url": "https://example.org", "n": 3}\''))
        data = mod.make_report('spark-monitor')
        self.assertEqual(data['file'], '/tmp/r.txt')
        self.assertEqual(data['n'], '3')

    def test_app_name_is_passed(self):
        mod = load(fake(self.dir, 'echo "{\\"file\\": \\"x $*\\"}"'))
        self.assertEqual(mod.make_report('spark-update')['file'], 'x --app spark-update')
        self.assertEqual(mod.make_report()['file'], 'x ')

    def test_failure_has_a_reason(self):
        mod = load(fake(self.dir, 'echo "no disk" >&2; exit 3'))
        with self.assertRaises(RuntimeError) as ctx:
            mod.make_report()
        self.assertIn('no disk', str(ctx.exception))

    def test_garbage_output(self):
        mod = load(fake(self.dir, 'echo not json'))
        with self.assertRaises(RuntimeError):
            mod.make_report()
        mod = load(fake(self.dir, 'echo "{}"'))
        with self.assertRaises(RuntimeError):
            mod.make_report()

    def test_short_path(self):
        mod = load(os.path.join(self.dir, 'x'))
        self.assertEqual(mod.short_path('/home/zed/r.txt', '/home/zed'), '~/r.txt')
        self.assertEqual(mod.short_path('/tmp/r.txt', '/home/zed'), '/tmp/r.txt')


if __name__ == '__main__':
    unittest.main()
