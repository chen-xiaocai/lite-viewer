"""Tests exercise disk writes and the actual loopback HTTP interface."""
import base64
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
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


if __name__ == '__main__':
    unittest.main()
