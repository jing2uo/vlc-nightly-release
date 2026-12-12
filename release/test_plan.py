from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
from plan import decide, prepare, source_pin, tag_for  # noqa: E402
from inputs import series  # noqa: E402

NOW = datetime(2026, 12, 12, 5, tzinfo=timezone.utc)
SHA = 'a' * 40


def latest(days_ago):
    published = NOW.timestamp() - days_ago * 86400
    release = dict(published_at=datetime.fromtimestamp(published, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
    return release, dict(schema=2, upstream_sha=SHA, build_key='k1')


class Source(unittest.TestCase):
    def test_recent_release_keeps_its_commit(self):
        self.assertEqual(source_pin(*latest(4.9), NOW, 'schedule'), SHA)

    def test_old_release_takes_master(self):
        self.assertEqual(source_pin(*latest(5), NOW, 'schedule'), '')

    def test_no_release_or_old_format_takes_master(self):
        self.assertEqual(source_pin(None, None, NOW, 'schedule'), '')
        release, data = latest(1)
        self.assertEqual(source_pin(release, dict(data, schema=1), NOW, 'schedule'), '')

    def test_manual_run_takes_master_or_requested_commit(self):
        self.assertEqual(source_pin(*latest(1), NOW, 'workflow_dispatch'), '')
        self.assertEqual(source_pin(*latest(1), NOW, 'workflow_dispatch', 'b' * 40), 'b' * 40)
        with self.assertRaises(ValueError):
            source_pin(*latest(1), NOW, 'workflow_dispatch', 'abc123')


class Decide(unittest.TestCase):
    def test_rebuild_only_on_new_inputs(self):
        _, data = latest(1)
        self.assertFalse(decide(dict(build_key='k1'), data))
        self.assertTrue(decide(dict(build_key='k2'), data))
        self.assertTrue(decide(dict(build_key='k1'), data, force=True))
        self.assertTrue(decide(dict(build_key='k1'), None))


class Naming(unittest.TestCase):
    def test_series_follows_configure(self):
        self.assertEqual(series('AC_INIT([vlc], [5.0.0-dev])\nVERSION_MAJOR=5\nVERSION_MINOR=0\n'), '5.0')
        with self.assertRaises(ValueError):
            series('AC_INIT([vlc], [4.0.0-dev])\n')

    def test_tag_is_unique_per_day(self):
        day = date(2026, 12, 12)
        self.assertEqual(tag_for('4.0', day, set()), '4.0-20261212')
        self.assertEqual(tag_for('4.0', day, {'4.0-20261212'}), '4.0-20261212.1')
        self.assertEqual(tag_for('4.0', day, {'4.0-20261212', '4.0-20261212.1'}), '4.0-20261212.2')


class Prepare(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        inputs = dict(series='4.0', version='4.0.0-dev-1-gabc', upstream_sha=SHA, build_key='k1',
                      qt_identity='q' * 64, runtime='org.kde.Platform//6.11', recipe_commit='c' * 40)
        (self.dir / 'inputs.json').write_text(json.dumps(inputs))
        for arch in ('x86_64', 'aarch64'):
            name = f'vlc-nightly-4.0-{arch}.tar.zst'
            (self.dir / name).write_bytes(arch.encode())
            report = dict(status='pass', build_key='k1', archive=name,
                          sha256=hashlib.sha256(arch.encode()).hexdigest())
            (self.dir / f'verification-{arch}.json').write_text(json.dumps(report))

    def test_release_json(self):
        self.assertEqual(prepare(self.dir, date(2026, 12, 12), set()), '4.0-20261212')
        data = json.loads((self.dir / 'release.json').read_text())
        self.assertEqual(data['assets']['aarch64']['size'], len(b'aarch64'))
        self.assertIn('vlc-nightly-4.0-x86_64.tar.zst', (self.dir / 'SHA256SUMS').read_text())

    def test_failed_or_mismatched_verification_blocks(self):
        for change in (dict(status='fail'), dict(build_key='other'), dict(sha256='0' * 64)):
            report_path = self.dir / 'verification-aarch64.json'
            original = report_path.read_text()
            report_path.write_text(json.dumps(dict(json.loads(original), **change)))
            with self.assertRaises(ValueError):
                prepare(self.dir, date(2026, 12, 12), set())
            report_path.write_text(original)


if __name__ == '__main__':
    unittest.main()
