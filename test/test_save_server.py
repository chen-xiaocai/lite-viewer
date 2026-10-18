"""Tests exercise disk writes and the actual loopback HTTP interface."""
import base64
import importlib.util
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('save_server', Path(__file__).resolve().parents[1] / 'app/save_server.py')
bridge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bridge)


class SaveTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / '中文 file.txt'
        self.path.write_bytes(b'original\n')
        self.server = bridge.BridgeServer(('127.0.0.1', 0), 'test-token')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.directory.cleanup()

    def request(self, route, data=None, token='test-token', origin='null', host=None):
        headers = {'X-LiteViewer-Token': token, 'Origin': origin}
        if host:
            headers['Host'] = host
        request = urllib.request.Request(self.url + route, data=json.dumps(data).encode() if data is not None else None, headers=headers)
        try:
            with self.opener.open(request) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def payload(self, text='修改\n第二行\n', **overrides):
        return {
            'path': str(self.path), 'name': self.path.name,
            'content': base64.b64encode(text.encode()).decode(),
            'encoding': 'UTF-8', 'newline': 'LF',
            'expected': bridge.read_document(str(self.path))['state'],
            **overrides,
        }

    def test_encodings_and_newlines(self):
        encodings = {
            'UTF-8': ('utf-8', b''), 'UTF-8 (BOM)': ('utf-8', b'\xef\xbb\xbf'),
            'UTF-16 LE': ('utf-16-le', b'\xff\xfe'), 'UTF-16 BE': ('utf-16-be', b'\xfe\xff'),
            'GB18030': ('gb18030', b''),
        }
        for encoding, (codec, bom) in encodings.items():
            for newline, separator in {'LF': '\n', 'CRLF': '\r\n', 'CR': '\r'}.items():
                with self.subTest(encoding=encoding, newline=newline):
                    status, result = self.request('/save', self.payload(encoding=encoding, newline=newline))
                    self.assertEqual(status, 200, result)
                    expected = bom + f'修改{separator}第二行{separator}'.encode(codec)
                    self.assertEqual(self.path.read_bytes(), expected)
                    self.assertEqual(base64.b64decode(result['content']), expected)
                    self.assertEqual(result['state'], bridge.read_document(str(self.path))['state'])

    def test_external_changes_conflict_then_force(self):
        payload = self.payload()
        self.path.write_bytes(b'external\n')
        status, result = self.request('/save', payload)
        self.assertEqual((status, result['code']), (409, 'conflict'))
        self.assertEqual(self.path.read_bytes(), b'external\n')
        payload['force'] = True
        self.assertEqual(self.request('/save', payload)[0], 200)
        self.assertEqual(self.path.read_text(), '修改\n第二行\n')

    def test_inode_and_content_changes_detected(self):
        payload = self.payload()
        original_stat = self.path.stat()
        replacement = self.path.with_name('replacement')
        replacement.write_bytes(b'original\n')
        os.utime(replacement, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
        os.replace(replacement, self.path)
        self.assertEqual(self.request('/save', payload)[0], 409)
        payload = self.payload()
        st = self.path.stat()
        self.path.write_bytes(b'changed!\n')
        os.utime(self.path, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(self.request('/save', payload)[0], 409)

    def test_permissions_symlinks_and_failed_write(self):
        self.path.chmod(0o640)
        link = self.path.with_name('link.txt')
        link.symlink_to(self.path)
        self.assertEqual(self.request('/save', self.payload(path=str(link)))[0], 200)
        self.assertTrue(link.is_symlink())
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
        old = self.path.read_bytes()
        with patch.object(bridge.os, 'replace', side_effect=OSError('simulated write failure')):
            status, result = self.request('/save', self.payload())
        self.assertEqual((status, result['code']), (500, 'io_error'))
        self.assertEqual(self.path.read_bytes(), old)
        self.assertEqual(list(self.path.parent.glob('.*.liteviewer-*')), [])
        self.path.chmod(0o444)
        self.assertEqual(self.request('/save', self.payload())[0], 500)
        self.assertEqual(self.path.read_bytes(), old)

    def test_save_as_then_direct_save(self):
        new_path = self.path.with_name('另存.md')
        with patch.object(bridge, 'choose_save_path', return_value=str(new_path)):
            status, saved = self.request('/save-as', self.payload(path=None))
        self.assertEqual(status, 200, saved)
        self.assertEqual(saved['path'], str(new_path))
        payload = self.payload('再次保存', path=saved['path'], expected=saved['state'])
        self.assertEqual(self.request('/save', payload)[0], 200)
        self.assertEqual(new_path.read_text(), '再次保存')
        self.assertEqual(self.path.read_bytes(), b'original\n')

    def test_unchanged_preserves_original_bytes(self):
        original = b'\xef\xbb\xbfline\r\nnext\nend\r'
        payload = self.payload(original=base64.b64encode(original).decode())
        self.assertEqual(self.request('/save', payload)[0], 200)
        self.assertEqual(self.path.read_bytes(), original)

    def test_read_and_cancelled_save_as(self):
        status, result = self.request('/read', {'path': str(self.path)})
        self.assertEqual(status, 200)
        self.assertEqual(base64.b64decode(result['content']), b'original\n')
        with patch.object(bridge, 'choose_save_path', side_effect=RuntimeError('用户取消了另存为')):
            status, result = self.request('/save-as', self.payload())
        self.assertEqual((status, result['code']), (409, 'cancelled'))
        self.assertEqual(self.path.read_bytes(), b'original\n')

    def test_auth_origin_host_and_bad_payload(self):
        self.assertEqual(self.server.server_address[0], '127.0.0.1')
        self.assertEqual(self.request('/health')[0], 200)
        self.assertEqual(self.request('/health', token='wrong')[0], 403)
        self.assertEqual(self.request('/save', self.payload(), token='wrong')[0], 403)
        self.assertEqual(self.request('/save', self.payload(), origin='https://example.com')[0], 403)
        self.assertEqual(self.request('/save', self.payload(), host='evil.example')[0], 403)
        self.assertEqual(self.request('/save', self.payload(content='!!!'))[0], 400)
        self.assertEqual(self.request('/save', self.payload(path='relative.txt'))[0], 400)
        self.assertEqual(self.request('/missing', self.payload())[0], 404)

    def test_external_change_during_write_is_rejected(self):
        payload = self.payload()
        real_chmod = bridge.os.chmod
        def change_during_write(path, mode):
            self.path.write_bytes(b'changed during write')
            real_chmod(path, mode)
        with patch.object(bridge.os, 'chmod', side_effect=change_during_write):
            status, result = self.request('/save', payload)
        self.assertEqual((status, result['code']), (409, 'conflict'))
        self.assertEqual(self.path.read_bytes(), b'changed during write')
        self.assertEqual(list(self.path.parent.glob('.*.liteviewer-*')), [])


    def test_shutdown_returns_complete_response(self):
        status, result = self.request('/shutdown', {})
        self.assertEqual((status, result), (200, {'ok': True}))
        deadline = time.time() + 3
        while self.thread.is_alive() and time.time() < deadline:
            time.sleep(.05)
        self.assertFalse(self.thread.is_alive())

    def test_read_binary(self):
        request = urllib.request.Request(
            self.url + '/read',
            data=json.dumps({'path': str(self.path), 'binary': True}).encode(),
            headers={'X-LiteViewer-Token': 'test-token', 'Origin': 'null'},
        )
        with self.opener.open(request) as response:
            self.assertEqual(response.headers['Content-Type'], 'application/octet-stream')
            self.assertEqual(response.read(), b'original\n')
            state = json.loads(base64.b64decode(response.headers['X-LiteViewer-State']))
        self.assertEqual(state, bridge.read_document(str(self.path))['state'])

    def test_save_echo_false(self):
        for encoding, codec, bom in [
            ('UTF-8', 'utf-8', b''), ('UTF-8 (BOM)', 'utf-8', b'\xef\xbb\xbf'),
            ('UTF-16 LE', 'utf-16-le', b'\xff\xfe'), ('UTF-16 BE', 'utf-16-be', b'\xfe\xff'),
        ]:
            with self.subTest(encoding=encoding):
                status, result = self.request('/save', self.payload(text='修改\n', encoding=encoding, newline='LF', echo=False))
                self.assertEqual(status, 200, result)
                self.assertNotIn('content', result)
                self.assertEqual(self.path.read_bytes(), bom + '修改\n'.encode(codec))

    def test_save_original_echo_false(self):
        original = b'\xef\xbb\xbfline\r\nnext\nend\r'
        payload = self.payload(original=base64.b64encode(original).decode(), echo=False)
        status, result = self.request('/save', payload)
        self.assertEqual(status, 200, result)
        self.assertNotIn('content', result)
        self.assertEqual(self.path.read_bytes(), original)

    def test_render_page_streaming_and_dedupe(self):
        resources = Path(self.directory.name) / 'resources'
        resources.mkdir()
        (resources / 'head.html').write_text('<!doctype html><head></head><body>')
        (resources / 'tail.html').write_text('</body></html>')
        data = bytes(range(256)) * (bridge.RENDER_CHUNK // 256 + 17)
        source = Path(self.directory.name) / 'big.bin'
        source.write_bytes(data)
        cache = Path(self.directory.name) / 'cache'
        with patch.object(bridge, 'ensure_bridge', return_value={'url': 'http://127.0.0.1:1', 'token': 'test-token'}):
            first = Path(bridge.render_page(resources, str(source), cache_dir=cache))
            second = Path(bridge.render_page(resources, str(source), cache_dir=cache))
        self.assertEqual(first, second)
        match = re.search(r'<script type="text/plain" id="lv-doc"[^>]*>(.*?)</script>', first.read_text(encoding='utf-8'), re.S)
        self.assertIsNotNone(match)
        self.assertEqual(base64.b64decode(match.group(1)), data)

    def test_render_page_dedupe_keeps_alias_path(self):
        resources = Path(self.directory.name) / 'resources'
        resources.mkdir()
        (resources / 'head.html').write_text('<!doctype html><head></head><body>')
        (resources / 'tail.html').write_text('</body></html>')
        source = Path(self.directory.name) / 'notes.md'
        source.write_text('# hi')
        alias = Path(self.directory.name) / 'notes'
        alias.symlink_to(source)
        cache = Path(self.directory.name) / 'cache'
        with patch.object(bridge, 'ensure_bridge', return_value={'url': 'http://127.0.0.1:1', 'token': 'test-token'}):
            alias_page = Path(bridge.render_page(resources, str(alias), cache_dir=cache))
            source_page = Path(bridge.render_page(resources, str(source), cache_dir=cache))
        self.assertNotEqual(alias_page, source_page)
        for page, expected in ((alias_page, alias), (source_page, source)):
            text = page.read_text(encoding='utf-8')
            match = re.search(r'id="lv-doc" data-path="([^"]+)"', text)
            self.assertIsNotNone(match)
            self.assertEqual(base64.b64decode(match.group(1)).decode(), os.path.abspath(expected))

    def test_cache_prune_ttl_and_size(self):
        cache = Path(self.directory.name) / 'cache'
        cache.mkdir()
        old = cache / 'v-old.html'
        old.write_text('x')
        os.utime(old, (time.time() - bridge.CACHE_TTL - 60,) * 2)
        now = time.time()
        fresh_old = cache / 'v-1.html'
        fresh_old.write_text('a' * 20)
        os.utime(fresh_old, (now - bridge.CACHE_MIN_AGE - 100, now - bridge.CACHE_MIN_AGE - 100))
        fresh_new = cache / 'v-2.html'
        fresh_new.write_text('b' * 20)
        os.utime(fresh_new, (now - 50, now - 50))
        stale_tmp = cache / '.v-tmp-stale.html'
        stale_tmp.write_text('x')
        os.utime(stale_tmp, (now - bridge.CACHE_TMP_TTL - 60, now - bridge.CACHE_TMP_TTL - 60))
        fresh_tmp = cache / '.v-tmp-fresh.html'
        fresh_tmp.write_text('y')
        with patch.object(bridge, 'CACHE_MAX_BYTES', 30):
            bridge.prune_cache(cache)
        self.assertFalse(old.exists())
        self.assertFalse(fresh_old.exists())
        self.assertTrue(fresh_new.exists())
        self.assertFalse(stale_tmp.exists())
        self.assertTrue(fresh_tmp.exists())

    def test_is_our_bridge_verification(self):
        state = Path(self.directory.name) / 'bridge.json'
        script = str(Path(bridge.__file__).resolve())
        matching = type('Result', (), {'returncode': 0, 'stdout': f'python {script} --state {state}'})()
        unrelated = type('Result', (), {'returncode': 0, 'stdout': '/usr/bin/other --state elsewhere'})()
        with patch.object(bridge.subprocess, 'run', return_value=matching):
            self.assertTrue(bridge.is_our_bridge(123, state))
        with patch.object(bridge.subprocess, 'run', return_value=unrelated):
            self.assertFalse(bridge.is_our_bridge(123, state))
        with patch.object(bridge, 'is_our_bridge', return_value=False), patch.object(bridge.os, 'kill') as kill:
            bridge.stop_stale_bridge({'pid': 123}, state)
            kill.assert_not_called()


if __name__ == '__main__':
    unittest.main()
