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
import http.client
import json
import os
import secrets
import signal
import subprocess
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

RENDER_CHUNK = 3 * 1024 * 1024  # base64 的 3 字节对齐块，避免块间 padding
CACHE_TTL = 24 * 60 * 60
CACHE_MIN_AGE = 10 * 60
CACHE_MAX_BYTES = 100 * 1024 * 1024
CACHE_TMP_TTL = 60 * 60
CACHE_DEDUPE = True
IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.ico', '.avif', '.apng'}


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
    if 'sha256' in expected:
        with open(path, 'rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != expected['sha256']:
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

    def send_binary(self, payload: bytes, state: dict[str, str]) -> None:
        # /read 的二进制分支：body 直接是文件字节，state 放在可被页面读取的响应头里。
        encoded_state = base64.b64encode(json.dumps(state).encode('utf-8')).decode('ascii')
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header('Content-Length', str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "null")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-LiteViewer-Token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Expose-Headers", "X-LiteViewer-State")
        self.send_header("X-LiteViewer-State", encoded_state)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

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
                if data.get('binary'):
                    raw, state = read_document_raw(str(data['path']))
                    self.send_binary(raw, state)
                    return
                result = read_document(str(data['path']))
            elif self.path == '/shutdown':
                # 先把响应写完再关闭，避免客户端读到不完整响应。
                self.send_json({"ok": True})
                threading.Thread(target=self.bridge.shutdown, daemon=True).start()
                return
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
            if data.get('original') is not None:
                # 未修改保存：服务端已有原始字节，无需再解码 content / UTF-8。
                payload = base64.b64decode(str(data['original']), validate=True)
            else:
                raw = base64.b64decode(str(data['content']), validate=True)
                text = raw.decode("utf-8")
                payload = encode_text(text, str(data.get("encoding", "UTF-8")), str(data.get("newline", "LF")))
        except (KeyError, ValueError, UnicodeDecodeError) as exc:
            raise BridgeError(f"内容无效：{exc}") from exc
        if len(payload) > 64 * 1024 * 1024:
            raise BridgeError('编辑后的文件超过 64 MB，无法保存', 413)
        with self.bridge.write_lock:
            expected = data.get('expected') if not save_as and not bool(data.get('force')) else None
            state = atomic_write(path, payload, expected)
        result = {"path": path, "state": state}
        if bool(data.get('echo', True)):
            result['content'] = base64.b64encode(payload).decode('ascii')
        return result


class BridgeServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], token: str) -> None:
        super().__init__(address, Handler)
        self.token = token
        self.version = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        self.write_lock = threading.Lock()


def read_document_raw(path: str) -> tuple[bytes, dict[str, str]]:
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
    return raw, state


def read_document(path: str) -> dict[str, Any]:
    raw, state = read_document_raw(path)
    return {'content': base64.b64encode(raw).decode('ascii'), 'state': state}


def is_our_bridge(pid: Any, state_path: Path) -> bool:
    """只对命令行同时指向本脚本和当前 state 文件的进程返回 True，避免误杀。"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0 or pid == os.getpid():
        return False
    try:
        result = subprocess.run(
            ['/bin/ps', '-p', str(pid), '-o', 'command='],
            capture_output=True, text=True, timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    command = result.stdout.strip()
    return result.returncode == 0 and str(Path(__file__).resolve()) in command and str(state_path) in command


def stop_stale_bridge(existing: dict[str, Any] | None, state_path: Path) -> None:
    if not isinstance(existing, dict) or not is_our_bridge(existing.get('pid'), state_path):
        return
    pid = int(existing['pid'])
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if not state_path.exists():
            return
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        except PermissionError:
            pass
        time.sleep(.05)
    if is_our_bridge(pid, state_path):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def ensure_bridge(cache: Path) -> dict[str, Any]:
    state_path = cache / 'bridge.json'
    with open(cache / 'bridge.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        existing = None
        try:
            existing = json.loads(state_path.read_text(encoding='utf-8'))
            request = urllib.request.Request(existing['url'] + '/health', headers={'X-LiteViewer-Token': existing['token']})
            # Localhost must never use an external-network proxy.
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(request, timeout=5) as response:
                health = json.load(response)
                if health.get('ok') and health.get('version') == hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
                    return existing
            if health.get('ok'):
                stop = urllib.request.Request(existing['url'] + '/shutdown', data=b'{}', headers={'X-LiteViewer-Token': existing['token']})
                with opener.open(stop, timeout=3) as response:
                    json.load(response)
                deadline = time.monotonic() + 2
                while state_path.exists() and time.monotonic() < deadline:
                    time.sleep(.05)
                if state_path.exists():
                    stop_stale_bridge(existing, state_path)
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
            stop_stale_bridge(existing, state_path)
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


def prune_cache(cache: Path) -> None:
    """删除过期页面，并把缓存总量控制在 CACHE_MAX_BYTES 以内。"""
    now = time.time()
    cutoff = now - CACHE_TTL
    # 崩溃/强杀留下的隐藏临时文件不会被 v-*.html 匹配，单独按较短 TTL 清理。
    for item in cache.glob('.v-tmp-*.html'):
        try:
            if item.stat().st_mtime < now - CACHE_TMP_TTL:
                item.unlink()
        except OSError:
            pass
    entries: list[tuple[float, int, Path]] = []
    for item in cache.glob('v-*.html'):
        try:
            st = item.stat()
        except OSError:
            continue
        if st.st_mtime < cutoff:
            try:
                item.unlink()
            except OSError:
                pass
            continue
        entries.append((st.st_mtime, st.st_size, item))
    total = sum(size for _, size, _ in entries)
    for mtime, size, item in sorted(entries):
        if total <= CACHE_MAX_BYTES:
            break
        # 最近打开的页面可能仍在浏览器标签页里，暂不按容量淘汰。
        if now - mtime < CACHE_MIN_AGE:
            continue
        try:
            item.unlink()
            total -= size
        except OSError:
            pass


def render_page(resources: Path, source: str | None, cache_dir: Path | None = None) -> str:
    cache = cache_dir or (Path.home() / 'Library/Caches/LiteViewer')
    cache.mkdir(parents=True, exist_ok=True)
    bridge = ensure_bridge(cache)
    prune_cache(cache)

    raw = b''
    st = None
    source_path = None
    target = None
    limit = 64 * 1024 * 1024

    def cache_target(stat: os.stat_result | None) -> Path | None:
        if not (CACHE_DEDUPE and source_path and stat is not None):
            return None
        head_stat = (resources / 'head.html').stat()
        tail_stat = (resources / 'tail.html').stat()
        server_stat = Path(__file__).stat()
        key = '|'.join(str(value) for value in (
            # 页面里嵌入的是 abspath（决定类型与相对资源基准），别名路径必须各自缓存。
            source_path, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns,
            stat.st_dev, stat.st_ino, int(stat.st_size > limit), bridge['token'],
            server_stat.st_size, server_stat.st_mtime_ns,
            head_stat.st_size, head_stat.st_mtime_ns, tail_stat.st_size, tail_stat.st_mtime_ns,
        ))
        return cache / f"v-{hashlib.sha256(key.encode()).hexdigest()[:32]}.html"

    if source:
        source_path = os.path.abspath(source)
        st = os.stat(source_path)
        # 先按 stat 命中缓存，避免重复读取大文件。
        target = cache_target(st)
        if target and target.exists():
            return str(target)
        if Path(source_path).suffix.lower() not in IMAGE_SUFFIXES:
            with open(source_path, 'rb') as stream:
                st = os.fstat(stream.fileno())
                raw = stream.read(limit)
                after = os.fstat(stream.fileno())
                if st.st_mtime_ns != after.st_mtime_ns or st.st_size != after.st_size:
                    raise RuntimeError('读取过程中文件发生变化，请重新打开')

    attributes = ''
    if source_path and st is not None:
        attrs = {
            'path': base64.b64encode(source_path.encode()).decode(), 'size': st.st_size,
            'mtime': st.st_mtime, 'mtime-ns': st.st_mtime_ns, 'dev': st.st_dev, 'ino': st.st_ino,
            'sha256': hashlib.sha256(raw).hexdigest(), 'truncated': int(st.st_size > limit), 'limit': limit,
        }
        attributes = ' '.join(f'data-{key}="{value}"' for key, value in attrs.items())

    target = cache_target(st)
    if target and target.exists():
        return str(target)

    head = (resources / 'head.html').read_bytes()
    tail = (resources / 'tail.html').read_bytes()
    metadata = f'<script type="text/plain" id="lv-bridge" data-url="{bridge["url"]}" data-token="{bridge["token"]}"></script>\n'.encode()
    open_tag = f'<script type="text/plain" id="lv-doc" {attributes}>'.encode()

    fd, tmp = tempfile.mkstemp(prefix='.v-tmp-', suffix='.html', dir=cache)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(head)
            stream.write(metadata)
            if source_path:
                stream.write(open_tag)
                for offset in range(0, len(raw), RENDER_CHUNK):
                    stream.write(base64.b64encode(raw[offset:offset + RENDER_CHUNK]))
                stream.write(b'</script>\n')
            stream.write(tail)
        if target is None:
            target = cache / f'v-{int(time.time())}-{secrets.token_hex(4)}.html'
        os.replace(tmp, target)
        return str(target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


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
    # SIGTERM 也要走正常关闭流程，确保 state 文件被清理。
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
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
