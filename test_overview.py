import base64
import gzip
import unittest
from unittest.mock import patch
import overview as o


class Overview(unittest.TestCase):
    def test_tray_version(self):
        cfg = o.PACKAGES['suwayomi-server-tray']
        project = b'project(suwayomi-server-tray VERSION 0.1.0 LANGUAGES CXX)'
        file = {'content': base64.b64encode(project), 'html_url': 'cmake'}
        with patch.object(o, 'data', side_effect=[[], [], file]):
            self.assertEqual(o.upstream(cfg), o.Release('0.1.0', 'cmake'))
        with patch.object(o, 'data', side_effect=[[], [{'name': 'v0.2.0'}]]):
            self.assertEqual(o.upstream(cfg).number, '0.2.0')

    def test_latest_release(self):
        stable = dict(tag_name='v1.33.0', published_at='2026-12-01', draft=False,
                      prerelease=False, html_url='stable')
        pre = dict(stable, tag_name='v1.34.0-pre', published_at='2026-12-02',
                   prerelease=True, html_url='preview')
        draft = dict(pre, draft=True, published_at='2026-12-03')
        with patch.object(o, 'data', return_value=[draft, stable, pre]):
            self.assertEqual(o.upstream(o.PACKAGES['zed-editor']),
                             o.Release('1.34.0', 'preview', True))
        with patch.object(o, 'data', return_value=[pre, dict(stable, published_at='2026-12-04')]):
            self.assertFalse(o.github_release('repo').prerelease)

    def test_numeric_prerelease(self):
        item = dict(tag_name='8.0.7', published_at='2026-12-01', draft=False,
                    prerelease=True, html_url='preview')
        with patch.object(o, 'data', return_value=[item]):
            release = o.upstream(o.PACKAGES['v2rayn'])
        rows = {'v2rayn': ('8.0.7', release, {})}
        with patch.object(o, 'PACKAGES', {'v2rayn': o.PACKAGES['v2rayn']}), \
                patch.object(o, 'compare', return_value=0) as compare:
            page = o.render(rows, dict.fromkeys(o.TARGETS.values(), {}))
        self.assertIn('[8.0.7](preview) `pre-release` | [🟢 8.0.7]', page)
        compare.assert_called_once_with(('0', '8.0.7', ''), ('0', '8.0.7', ''))

    def test_numeric(self):
        self.assertEqual(o.version('v7.5.3'), '7.5.3')
        with self.assertRaises(ValueError):
            o.version('v7.5.3-beta')

    def test_primary(self):
        index = b'<repomd xmlns="urn:repo"><data type="primary"><location href="repodata/a.gz"/></data></repomd>'
        rpm = b'<metadata xmlns="urn:common"><package><name>bottles</name><arch>noarch</arch><version epoch="0" ver="67.12" rel="1.fc45"/><location href="01234567-bottles/bottles.rpm"/></package></metadata>'
        with patch.object(o, 'fetch', side_effect=[index, gzip.compress(rpm)]):
            self.assertEqual(o.primary('target')['bottles'], (('0','67.12','1.fc45'),1234567))

    def test_failed(self):
        pkgs = {'bottles': (('0','67.11','1'),123)}
        with patch.object(o, 'compare', return_value=-1):
            result = o.cell('bottles', 'f', pkgs, {'f': (124, 'failed')}, '67.12')
        self.assertIn('🟡 67.11', result)
        self.assertIn('/build/123/', result)
        self.assertIn('00000124-bottles/builder-live.log.gz', result)

    def test_unknown(self):
        self.assertIn('Unknown', o.cell('x','f',None,{},None))
        self.assertIn('—', o.cell('x','f',{}, {},None))

    def test_building(self):
        self.assertIn('Building', o.cell('x','f',{}, {'f': (1,'running')},None))

    def test_rpm(self):
        try:
            import rpm
        except ImportError:
            self.skipTest('Needs python3-rpm')
        self.assertEqual(o.mark('1.10','1.9'), '🟣 ')
        self.assertEqual(o.mark('1.10','1.10'), '🟢 ')
