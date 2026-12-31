"""F-P2-02 回归：assets fetch 精确文件名匹配、解压/版本核验入回退链（全离线本地服务/临时文件）。

含 2026-12-31 review 走查修复（P2）：传输层截断异常（http.client.IncompleteRead 等）
纳入回退链捕获集——截断响应降级下一层而不是中止整链。
"""

from __future__ import annotations

import io
import os
import tarfile
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import pytest

from procedo.contrib.scaffold import assets, fetch_sdist
from procedo.contrib.scaffold.assets import _expected_sdist_names, _SdistLinkParser


def _tar_sdist(
    inner_version: str, *, omit_version: bool = False, with_pkg_info: bool = False
) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        prefix = f"procedo-{inner_version}"
        body = (
            '[project]\nname="procedo"\n'
            if omit_version
            else (f'[project]\nname="procedo"\nversion="{inner_version}"\n')
        )
        py_bytes = body.encode()
        info = tarfile.TarInfo(f"{prefix}/pyproject.toml")
        info.size = len(py_bytes)
        tf.addfile(info, io.BytesIO(py_bytes))
        if with_pkg_info:
            pi = f"Metadata-Version: 2.1\nName: procedo\nVersion: {inner_version}\n".encode()
            pi_info = tarfile.TarInfo(f"{prefix}/PKG-INFO")
            pi_info.size = len(pi)
            tf.addfile(pi_info, io.BytesIO(pi))
    return buf.getvalue()


def _tmp_archive(payload: bytes, filename: str) -> tuple[Path, str]:
    fd, tmp_name = tempfile.mkstemp(prefix="test_f_p2_02_", suffix=filename[filename.index(".") :])
    os.close(fd)
    Path(tmp_name).write_bytes(payload)
    return Path(tmp_name), filename


def test_f_p2_02_parser_matches_exact_filename_only() -> None:
    html = (
        '<a href="https://m/simple/packages/procedo-0.4.0.post1.tar.gz">post1</a>'
        '<a href="https://m/simple/packages/procedo-0.4.0rc1.tar.gz">rc1</a>'
        '<a href="https://m/simple/packages/procedo-0.4.0.tar.gz#sha256=abc">exact</a>'
        '<a href="https://m/simple/packages/procedo-0.4.0.zip">zip</a>'
    )
    p1 = _SdistLinkParser("procedo-0.4.0")
    p1.feed(html)
    assert {Path(urlparse(h).path).name for h in p1.hrefs} == {
        "procedo-0.4.0.tar.gz",
        "procedo-0.4.0.zip",
    }
    p2 = _SdistLinkParser(_expected_sdist_names("procedo", "0.4.0"))
    p2.feed(html)
    assert p2.hrefs == p1.hrefs
    assert len(p2.collected_hrefs) == 2  # 兼容属性别名


def test_f_p2_02_simple_http_picks_exact_over_alphabetical_post_rc(tmp_path: Path) -> None:
    files = {
        "procedo-0.4.0.post1.tar.gz": _tar_sdist("0.4.0.post1"),
        "procedo-0.4.0rc1.tar.gz": _tar_sdist("0.4.0rc1"),
        "procedo-0.4.0.tar.gz": _tar_sdist("0.4.0"),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path.endswith("/json"):
                self.send_response(404)
                self.end_headers()
                return
            if path.endswith("/simple/procedo/"):
                links = "".join(f'<a href="/files/{name}">{name}</a>' for name in sorted(files))
                body = f"<html><body>{links}</body></html>".encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path.startswith("/files/") and path[7:] in files:
                body = files[path[7:]]
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        port = srv.server_address[1]
        dest = tmp_path / "out"
        res = fetch_sdist(dest, version="0.4.0", index_url=f"http://127.0.0.1:{port}/simple")
        assert res.method == "simple_index"
        assert res.archive_name == "procedo-0.4.0.tar.gz"
        assert 'version="0.4.0"' in (dest / "pyproject.toml").read_text(encoding="utf-8")
    finally:
        srv.shutdown()
        srv.server_close()


def test_f_p2_02_corrupt_archive_reaches_pip_fallback_and_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """报告场景 B：JSON 失败 + simple 返回 HTML 非压缩包 → 捕获 ReadError 回退 pip download。"""
    pip_calls: list[str] = []
    monkeypatch.setattr(
        assets, "_try_json_api", lambda *a, **k: (_ for _ in ()).throw(ValueError("no json"))
    )
    monkeypatch.setattr(
        assets,
        "_try_simple_index",
        lambda *a, **k: _tmp_archive(b"<html>not a tarball</html>", "procedo-9.8.5.tar.gz"),
    )

    def fake_pip(*a: object, **k: object) -> tuple[Path, str]:
        pip_calls.append("called")
        return _tmp_archive(_tar_sdist("9.8.5"), "procedo-9.8.5.tar.gz")

    monkeypatch.setattr(assets, "_fallback_pip_download", fake_pip)
    dest = tmp_path / "nonexistent_parent" / "dest"
    res = fetch_sdist(dest, version="9.8.5", index_url="http://mirror.invalid/simple")
    assert res.method == "pip_download"
    assert pip_calls == ["called"]
    assert len(res.notes) == 2 and "JSON API 不可用" in res.notes[0]
    assert (
        "ReadError" in res.notes[1] or "TarError" in res.notes[1] or "tar" in res.notes[1].lower()
    )
    assert (dest / "pyproject.toml").is_file()
    assert [p.name for p in tmp_path.iterdir()] == ["nonexistent_parent"]  # 无 staging 残留


def test_f_p2_02_inner_version_mismatch_and_missing_version_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """JSON 包名对但包内版本不符 → 拒；simple 缺版本声明 → 拒；pip 包内 PKG-INFO 版本精确 → 收。"""
    monkeypatch.setattr(
        assets,
        "_try_json_api",
        lambda *a, **k: _tmp_archive(_tar_sdist("9.8.4"), "procedo-9.8.5.tar.gz"),
    )
    monkeypatch.setattr(
        assets,
        "_try_simple_index",
        lambda *a, **k: _tmp_archive(
            _tar_sdist("9.8.5", omit_version=True), "procedo-9.8.5.tar.gz"
        ),
    )
    monkeypatch.setattr(
        assets,
        "_fallback_pip_download",
        lambda *a, **k: _tmp_archive(
            _tar_sdist("9.8.5", omit_version=True, with_pkg_info=True), "procedo-9.8.5.tar.gz"
        ),
    )
    dest = tmp_path / "full_chain"
    res = fetch_sdist(dest, version="9.8.5", index_url="http://mirror.invalid/simple")
    assert res.method == "pip_download"
    assert (dest / "pyproject.toml").is_file()
    assert len(res.notes) == 2


def test_f_p2_02_bad_zip_falls_back_and_all_bad_raises_clean_runtime_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        assets,
        "_try_json_api",
        lambda *a, **k: _tmp_archive(b"PK\x03\x04broken-not-zip", "procedo-9.8.5.zip"),
    )
    monkeypatch.setattr(
        assets,
        "_try_simple_index",
        lambda *a, **k: _tmp_archive(_tar_sdist("9.8.5"), "procedo-9.8.5.tar.gz"),
    )
    res = fetch_sdist(tmp_path / "zip_ok", version="9.8.5")
    assert res.method == "simple_index"  # BadZipFile 被捕获回退，未直接崩溃

    created: list[Path] = []

    def bad_fetch(name: str, payload: bytes) -> tuple[Path, str]:
        p, fn = _tmp_archive(payload, name)
        created.append(p)
        return p, fn

    monkeypatch.setattr(
        assets, "_try_json_api", lambda *a, **k: bad_fetch("procedo-9.8.5.tar.gz", b"not tar")
    )
    monkeypatch.setattr(
        assets,
        "_try_simple_index",
        lambda *a, **k: bad_fetch("procedo-9.8.5.tar.gz", b"<html>x</html>"),
    )
    monkeypatch.setattr(
        assets,
        "_fallback_pip_download",
        lambda *a, **k: bad_fetch("procedo-9.8.5.tar.gz", _tar_sdist("0.0.1")),
    )
    dest = tmp_path / "never_created"
    with pytest.raises(RuntimeError, match="所有 sdist 获取途径均失败"):
        fetch_sdist(dest, version="9.8.5")
    assert not dest.exists()  # 不留半成品目录
    assert all(not p.exists() for p in created)  # 各级临时归档全部清理


def test_review_truncated_body_incomplete_read_falls_through_tiers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """2026-12-31 review P2 回归：传输层截断异常入回退链，不中止逐级降级。

    ``http.client.IncompleteRead``/``BadStatusLine`` 不是 OSError/URLError 子类——
    修前不在 catchable 元组里，JSON 层下载中断会直接穿出 fetch_sdist，
    simple 直链与 pip download 两级回退整链失效。
    """
    import http.client

    def truncated(*a: object, **k: object) -> tuple[Path, str]:
        raise http.client.IncompleteRead(b"procedo-9", 4096)

    monkeypatch.setattr(assets, "_try_json_api", truncated)
    monkeypatch.setattr(
        assets,
        "_try_simple_index",
        lambda *a, **k: _tmp_archive(_tar_sdist("9.8.5"), "procedo-9.8.5.tar.gz"),
    )
    dest = tmp_path / "trunc"
    res = fetch_sdist(dest, version="9.8.5")
    assert res.method == "simple_index"
    assert "IncompleteRead" in res.notes[0]
    assert (dest / "pyproject.toml").is_file()


def test_review_truncated_gzip_eoferror_falls_through_tiers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """2026-12-31 二轮 review P3 回归：截断 gzip 解包抛裸 EOFError 也入回退链。

    Content-Length 完整但 gzip 流提前结束（无 Content-Length 强制的服务）时，
    ``tarfile.open`` 从 gzip 层抛裸 ``EOFError``——既不是 TarError 也不是 OSError
    子类，修前会中止逐级回退。
    """
    full = _tar_sdist("9.8.5")
    monkeypatch.setattr(
        assets,
        "_try_json_api",
        lambda *a, **k: _tmp_archive(full[: len(full) // 3], "procedo-9.8.5.tar.gz"),
    )
    monkeypatch.setattr(
        assets,
        "_try_simple_index",
        lambda *a, **k: _tmp_archive(_tar_sdist("9.8.5"), "procedo-9.8.5.tar.gz"),
    )
    res = fetch_sdist(tmp_path / "eof", version="9.8.5")
    assert res.method == "simple_index"
    assert "EOFError" in res.notes[0]
    assert (tmp_path / "eof" / "pyproject.toml").is_file()
