#!/usr/bin/env python3
"""Local file bridge used by the browser viewer.

The viewer cannot write an arbitrary absolute path from a file:// page.  This
small loopback-only service performs the write after checking a per-install
random token and the file state supplied by the page.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import fcntl
import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


def file_state(path: str) -> dict[str, str]:
    st = os.stat(path)
    return {
        "size": str(st.st_size),
        "mtime_ns": str(st.st_mtime_ns),
        "dev": str(st.st_dev),
        "ino": str(st.st_ino),
    }


def normalize_newlines(text: str, newline: str) -> str:
    if newline not in {"LF", "CRLF", "CR"}:
        newline = "LF"
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.replace("\n", {"LF": "\n", "CRLF": "\r\n", "CR": "\r"}[newline])


def encode_text(text: str, encoding: str, newline: str) -> bytes:
    text = normalize_newlines(text, newline)
    if encoding == "UTF-8 (BOM)":
        return b"\xef\xbb\xbf" + text.encode("utf-8")
    if encoding == "UTF-16 LE":
        return b"\xff\xfe" + text.encode("utf-16-le")
    if encoding == "UTF-16 BE":
        return b"\xfe\xff" + text.encode("utf-16-be")
    if encoding == "GB18030":
        return text.encode("gb18030")
    return text.encode("utf-8")


def atomic_write(path: str, payload: bytes, expected: dict[str, Any] | None = None) -> dict[str, str]:
    target = Path(os.path.realpath(path))
    parent = target.parent
    if not target.is_absolute():
        raise ValueError("保存路径必须是绝对路径")
    parent.stat()
    if target.exists() and not os.access(target, os.W_OK):
        raise PermissionError("文件为只读，无法覆盖；请另存为")
    old_mode = os.stat(target).st_mode & 0o777 if target.exists() else 0o600
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.liteviewer-", dir=parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp, old_mode)
        if expected is not None and not same_state(path, expected):
            raise BridgeError('文件已在其他程序中修改', 409, 'conflict')
        os.replace(tmp, target)
        try:
            dir_fd = os.open(parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
        result = file_state(path)
        result['sha256'] = hashlib.sha256(payload).hexdigest()
        return result
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def same_state(path: str, expected: dict[str, Any] | None) -> bool:
    if not expected:
        return True
    try:
        current = file_state(path)
    except FileNotFoundError:
        return False
    for key in ("size", "mtime_ns", "dev", "ino"):
        if key in expected and str(expected[key]) != current[key]:
            return False
    if 'sha256' in expected and hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected['sha256']:
        return False
    return True


def choose_save_path(name: str) -> str:
    # Arguments are passed separately to osascript, so a filename cannot
    # inject shell or AppleScript source.
    script = r'''
on run argv
    set suggested to item 1 of argv
    set picked to choose file name with prompt "Lite Viewer：另存为" default name suggested
    return POSIX path of picked
end run
'''
    result = subprocess.run(
        ["/usr/bin/osascript", "-e", script, name],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        if '(-128)' in result.stderr:
            raise RuntimeError("用户取消了另存为")
        raise OSError(result.stderr or '无法打开 macOS 保存对话框')
    path = result.stdout.strip()
    if not path:
        raise RuntimeError("没有选择保存路径")
    return path


class BridgeError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "error") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


class Handler(BaseHTTPRequestHandler):
    server_version = "LiteViewerBridge/1"

    def log_message(self, format: str, *args: object) -> None:
        # The service is intentionally quiet; errors are returned to the page.
        return

    @property
    def bridge(self) -> "BridgeServer":
        return self.server  # type: ignore[return-value]

    def headers_json(self, status: int = 200, length: int = 0) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header('Content-Length', str(length))
        self.send_header("Access-Control-Allow-Origin", "null")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-LiteViewer-Token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.headers_json(status, len(body))
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.headers_json(204)

    def authorized(self) -> bool:
        host = self.headers.get('Host', '')
        origin = self.headers.get('Origin')
        return host == f'127.0.0.1:{self.bridge.server_port}' and origin in (None, 'null') and secrets.compare_digest(
            self.headers.get("X-LiteViewer-Token", ""), self.bridge.token
        )

    def do_GET(self) -> None:
        if self.path != "/health":
            self.send_json({"ok": False, "error": "找不到接口"}, 404)
            return
        if not self.authorized():
            self.send_json({"ok": False, "error": "令牌无效"}, 403)
            return
        self.send_json({"ok": True, 'version': self.bridge.version})

    def do_POST(self) -> None:
        if not self.authorized():
            self.send_json({"ok": False, "error": "令牌无效"}, 403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 128 * 1024 * 1024:
                raise BridgeError("请求内容过大或为空", 413)
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                raise BridgeError('请求必须是 JSON 对象')
            if self.path == "/save":
                result = self.save(data, save_as=False)
            elif self.path == "/save-as":
                result = self.save(data, save_as=True)
            elif self.path == '/read':
                result = read_document(str(data['path']))
            elif self.path == '/shutdown':
                result = {}
                threading.Thread(target=self.bridge.shutdown, daemon=True).start()
            else:
                raise BridgeError("找不到接口", 404)
            self.send_json({"ok": True, **result})
        except BridgeError as exc:
            self.send_json({"ok": False, "code": exc.code, "error": str(exc)}, exc.status)
        except (UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError, binascii.Error) as exc:
            self.send_json({"ok": False, "code": "bad_request", "error": str(exc)}, 400)
        except OSError as exc:
            self.send_json({"ok": False, "code": "io_error", "error": str(exc)}, 500)
        except RuntimeError as exc:
            self.send_json({"ok": False, "code": "cancelled", "error": str(exc)}, 409)

    def save(self, data: dict[str, Any], save_as: bool) -> dict[str, Any]:
        path = str(data.get("path", "")) if not save_as else ""
        if save_as:
            path = choose_save_path(str(data.get("name", "untitled.txt")))
        if not os.path.isabs(path):
            raise BridgeError("保存路径必须是绝对路径")
        if not save_as and not isinstance(data.get('expected'), dict):
            raise BridgeError('缺少文件版本，请重新打开文件后保存')
        try:
            raw = base64.b64decode(str(data["content"]), validate=True)
            text = raw.decode("utf-8")
        except (KeyError, ValueError, UnicodeDecodeError) as exc:
            raise BridgeError(f"内容无效：{exc}") from exc
        if not save_as and not bool(data.get("force")) and not same_state(path, data.get("expected")):
            raise BridgeError("文件已在其他程序中修改", 409, "conflict")
        payload = base64.b64decode(data['original'], validate=True) if data.get('original') is not None else encode_text(text, str(data.get("encoding", "UTF-8")), str(data.get("newline", "LF")))
        if len(payload) > 64 * 1024 * 1024:
            raise BridgeError('编辑后的文件超过 64 MB，无法保存', 413)
        with self.bridge.write_lock:
            if not save_as and not bool(data.get('force')) and not same_state(path, data.get('expected')):
                raise BridgeError('文件已在其他程序中修改', 409, 'conflict')
            expected = data.get('expected') if not save_as and not bool(data.get('force')) else None
            result = atomic_write(path, payload, expected)
        return {"path": path, "state": result, 'content': base64.b64encode(payload).decode('ascii')}


class BridgeServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], token: str) -> None:
        super().__init__(address, Handler)
        self.token = token
        self.version = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        self.write_lock = threading.Lock()


def read_document(path: str) -> dict[str, Any]:
    if not os.path.isabs(path):
        raise ValueError('文件路径必须是绝对路径')
    with open(path, 'rb') as stream:
        st = os.fstat(stream.fileno())
        raw = stream.read(64 * 1024 * 1024 + 1)
        after = os.fstat(stream.fileno())
    if len(raw) > 64 * 1024 * 1024:
        raise ValueError('文件超过 64 MB，无法完整载入编辑')
    if st.st_mtime_ns != after.st_mtime_ns or st.st_size != after.st_size:
        raise ValueError('读取过程中文件发生变化，请重试')
    state = {key: str(value) for key, value in {
        'size': st.st_size, 'mtime_ns': st.st_mtime_ns, 'dev': st.st_dev, 'ino': st.st_ino,
    }.items()}
    state['sha256'] = hashlib.sha256(raw).hexdigest()
    return {'content': base64.b64encode(raw).decode('ascii'), 'state': state}


def ensure_bridge(cache: Path) -> dict[str, Any]:
    state_path = cache / 'bridge.json'
    with open(cache / 'bridge.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            existing = json.loads(state_path.read_text(encoding='utf-8'))
            request = urllib.request.Request(existing['url'] + '/health', headers={'X-LiteViewer-Token': existing['token']})
            # Localhost must never use an external-network proxy.
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(request, timeout=1) as response:
                health = json.load(response)
                if health.get('ok') and health.get('version') == hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
                    return existing
            if health.get('ok'):
                stop = urllib.request.Request(existing['url'] + '/shutdown', data=b'{}', headers={'X-LiteViewer-Token': existing['token']})
                with opener.open(stop, timeout=1) as response:
                    json.load(response)
                deadline = time.monotonic() + 2
                while state_path.exists() and time.monotonic() < deadline:
                    time.sleep(.05)
        except (OSError, ValueError, KeyError):
            pass
        state_path.unlink(missing_ok=True)
        with open(cache / 'bridge.log', 'ab') as log:
            process = subprocess.Popen(
                [os.sys.executable, str(Path(__file__).resolve()), '--state', str(state_path)],
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
            )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError('保存服务启动失败，请查看 bridge.log')
            if state_path.exists():
                return json.loads(state_path.read_text(encoding='utf-8'))
            time.sleep(.05)
        raise RuntimeError('保存服务启动超时')


def render_page(resources: Path, source: str | None) -> str:
    cache = Path.home() / 'Library/Caches/LiteViewer'
    cache.mkdir(parents=True, exist_ok=True)
    bridge = ensure_bridge(cache)
    cutoff = time.time() - 86400
    for item in cache.glob('v-*.html'):
        if item.stat().st_mtime < cutoff:
            item.unlink(missing_ok=True)
    payload = ''
    if source:
        source = os.path.abspath(source)
        st = os.stat(source)
        limit = 64 * 1024 * 1024
        raw = b''
        if Path(source).suffix.lower() not in {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.ico', '.avif', '.apng'}:
            with open(source, 'rb') as stream:
                st = os.fstat(stream.fileno())
                raw = stream.read(limit)
                after = os.fstat(stream.fileno())
                if st.st_mtime_ns != after.st_mtime_ns or st.st_size != after.st_size:
                    raise RuntimeError('读取过程中文件发生变化，请重新打开')
        attrs = {
            'path': base64.b64encode(source.encode()).decode(), 'size': st.st_size,
            'mtime': st.st_mtime, 'mtime-ns': st.st_mtime_ns, 'dev': st.st_dev, 'ino': st.st_ino,
            'sha256': hashlib.sha256(raw).hexdigest(), 'truncated': int(st.st_size > limit), 'limit': limit,
        }
        attributes = ' '.join(f'data-{key}="{value}"' for key, value in attrs.items())
        payload = f'<script type="text/plain" id="lv-doc" {attributes}>{base64.b64encode(raw).decode()}</script>\n'
    metadata = f'<script type="text/plain" id="lv-bridge" data-url="{bridge["url"]}" data-token="{bridge["token"]}"></script>\n'
    html = (resources / 'head.html').read_text(encoding='utf-8') + metadata + payload + (resources / 'tail.html').read_text(encoding='utf-8')
    fd, path = tempfile.mkstemp(prefix=f'v-{int(time.time())}-', suffix='.html', dir=cache)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(html)
    return path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state")
    parser.add_argument("--token", default="")
    parser.add_argument('--render', action='store_true')
    parser.add_argument('--resources')
    parser.add_argument('--source')
    args = parser.parse_args()
    if args.render:
        print(render_page(Path(args.resources), args.source))
        return 0
    if not args.state:
        parser.error('--state is required when running the bridge')
    token = args.token or secrets.token_urlsafe(32)
    server = BridgeServer(("127.0.0.1", 0), token)
    state_path = Path(args.state)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state = {
        "url": f"http://127.0.0.1:{server.server_port}",
        "token": token,
        "pid": os.getpid(),
    }
    fd, tmp = tempfile.mkstemp(prefix='bridge-', suffix='.tmp', dir=state_path.parent)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump(state, stream)
    os.replace(tmp, state_path)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        try:
            state_path.unlink()
        except FileNotFoundError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
