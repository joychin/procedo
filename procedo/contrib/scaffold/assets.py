"""周边资产 sdist 取用（``procedo assets fetch``）：只下载解包，绝不 pip install。"""

from __future__ import annotations

import http.client
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

from procedo.contrib.scaffold.sdist_unpack import fetch_verify_place

__all__ = ["FetchResult", "fetch_sdist"]


@dataclass
class FetchResult:
    dest: Path
    version: str
    method: str  # json_api / simple_index / pip_download
    archive_name: str
    notes: list[str] = field(default_factory=list)


def _json_base_from_index(index_url: str) -> str:
    """由 simple 索引地址推导 PyPI JSON API 前缀（…/simple → …/pypi）。"""
    base = index_url.rstrip("/")
    if base.endswith("/simple"):
        return base[: -len("/simple")] + "/pypi"
    if base.endswith("/json"):
        return base[: -len("/json")]
    return base + "/pypi"


def _select_sdist_url(payload: dict[str, Any]) -> str:
    for item in payload.get("urls") or []:
        if isinstance(item, dict) and item.get("packagetype") == "sdist" and item.get("url"):
            return str(item["url"])
    raise ValueError("JSON 元数据中未找到 packagetype=sdist 的分发文件")


def _try_json_api(version: str, package: str, index_url: str, timeout: float) -> tuple[Path, str]:
    """JSON API 路径 → (下载的归档临时路径, 文件名)。失败抛异常交给上层回退。"""
    json_base = _json_base_from_index(index_url)
    url = f"{json_base}/{package}/{version}/json"
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    sdist_url = _select_sdist_url(payload)
    filename = sdist_url.rstrip("/").rsplit("/", 1)[-1]
    suffix = ".tar.gz" if filename.endswith(".tar.gz") else Path(filename).suffix or ".tar.gz"
    fd, tmp_name = tempfile.mkstemp(prefix="procedo_sdist_", suffix=suffix)
    os.close(fd)
    out = Path(tmp_name)
    try:
        with urllib.request.urlopen(sdist_url, timeout=timeout) as r, out.open("wb") as w:
            shutil.copyfileobj(r, w)
    except Exception:
        out.unlink(missing_ok=True)
        raise
    return out, filename


def _expected_sdist_names(package: str, version: str) -> frozenset[str]:
    norm_pkg = re.sub(r"[-_.]+", "_", package)  # PEP 625 下划线归一化包名
    stems = {f"{package}-{version}", f"{norm_pkg}-{version}"}
    return frozenset(s + ext for s in stems for ext in (".tar.gz", ".zip"))


class _SdistLinkParser(HTMLParser):
    """极简 PEP 503 simple 页解析：只收精确目标版本文件名（排除 .post/.rc 前缀近似项）。"""

    def __init__(self, expected: str | frozenset[str] | set[str]) -> None:
        super().__init__()
        if isinstance(expected, str):
            self.expected_names: frozenset[str] = frozenset(
                {f"{expected}.tar.gz", f"{expected}.zip"}
            )
        else:
            self.expected_names = frozenset(expected)
        self.hrefs: list[str] = []
        self.collected_hrefs = self.hrefs

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        for k, v in attrs:
            if k == "href" and v:
                fname = unquote(Path(urlparse(v).path).name)
                if fname in self.expected_names and v not in self.hrefs:
                    self.hrefs.append(v)


def _download_url(url: str, filename: str, timeout: float) -> Path:
    suffix = ".tar.gz" if filename.endswith(".tar.gz") else ".zip"
    fd, tmp_name = tempfile.mkstemp(prefix="procedo_sdist_", suffix=suffix)
    os.close(fd)
    out = Path(tmp_name)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r, out.open("wb") as w:
            shutil.copyfileobj(r, w)
    except Exception:
        out.unlink(missing_ok=True)
        raise
    return out


def _try_simple_index(
    version: str, package: str, index_url: str, timeout: float
) -> tuple[Path, str]:
    """回退一：直接抓 PEP 503 simple HTML 页解析 sdist 直链（无需 pip、不触发构建）。"""
    simple_url = f"{index_url.rstrip('/')}/{package}/"
    with urllib.request.urlopen(simple_url, timeout=timeout) as resp:
        html_text = resp.read().decode("utf-8", errors="replace")
    parser = _SdistLinkParser(_expected_sdist_names(package, version))
    parser.feed(html_text)
    if not parser.hrefs:
        raise ValueError(f"simple 页未找到精确版本 {package}-{version} 的 sdist 链接：{simple_url}")
    ordered = sorted(
        parser.hrefs, key=lambda u: (not u.split("?")[0].split("#")[0].endswith(".tar.gz"), u)
    )
    full_url = urljoin(simple_url, ordered[0])
    filename = Path(urlparse(full_url).path).name
    return _download_url(full_url, filename, timeout), filename


def _fallback_pip_download(
    version: str, package: str, index_url: str | None, timeout: float
) -> tuple[Path, str]:
    """回退二：pip download --no-deps --no-binary :all:（只取归档，兼容无 pip 的 uv 环境）。"""
    if importlib.util.find_spec("pip") is not None:
        runner = [sys.executable, "-m", "pip"]
    else:
        pip_bin = shutil.which("pip3") or shutil.which("pip")
        if pip_bin is None:
            raise RuntimeError("环境内既无 pip 模块也无 pip3 可执行文件，无法走 pip download 回退")
        runner = [pip_bin]
    with tempfile.TemporaryDirectory(prefix="procedo_pipdl_") as tmp:
        cmd = [
            *runner,
            "download",
            "--no-deps",
            "--no-binary",
            ":all:",
            f"{package}=={version}",
            "-d",
            tmp,
        ]
        if index_url:
            cmd += ["--index-url", index_url]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=max(timeout * 4, 120))
        if proc.returncode != 0:
            raise RuntimeError(
                f"pip download 回退也失败（exit {proc.returncode}）：{proc.stderr[-500:]}"
            )
        archives = sorted(Path(tmp).glob("*.tar.gz")) + sorted(Path(tmp).glob("*.zip"))
        if not archives:
            raise RuntimeError(f"pip download 未产出 sdist 文件：{proc.stdout[-300:]}")
        archive = archives[0]
        persist = Path(tempfile.gettempdir()) / f"procedo_sdist_keep_{os.getpid()}_{archive.name}"
        shutil.copy2(archive, persist)
        return persist, archive.name


def fetch_sdist(
    dest: str | Path,
    *,
    version: str | None = None,
    index_url: str | None = None,
    timeout: float = 30.0,
    package: str = "procedo",
) -> FetchResult:
    """按已装（或指定）procedo 版本取 sdist 解包到 ``dest``；只解包不安装、不进 site-packages。

    三级回退（JSON API → PEP 503 simple 直链 → pip download）对「下载 + 解压 + 版本核验」整体生效；
    ``dest`` 已存在且非空时拒绝（防覆盖用户目录），全部失败时不留下半成品目录。
    """
    ver = version or importlib.metadata.version(package)
    index = index_url or "https://pypi.org/simple"
    dest_path = Path(dest).resolve()
    if dest_path.exists() and (not dest_path.is_dir() or any(dest_path.iterdir())):
        raise FileExistsError(f"目标目录非空，拒绝覆盖：{dest_path}")
    dest_existed_before = dest_path.exists()
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    catchable = (
        urllib.error.URLError,
        # IncompleteRead/BadStatusLine 等传输层异常不是 OSError/URLError 子类、
        # 截断 gzip 在解包时抛裸 EOFError——不收进来会让截断响应中止逐级回退
        # 而不是降级到下一层
        http.client.HTTPException,
        EOFError,
        TimeoutError,
        ValueError,
        OSError,
        tarfile.TarError,
        zipfile.BadZipFile,
        RuntimeError,
        subprocess.SubprocessError,
    )
    tiers: list[tuple[str, Callable[[], tuple[Path, str]], str]] = [
        ("json_api", lambda: _try_json_api(ver, package, index, timeout), "JSON API 不可用"),
        (
            "simple_index",
            lambda: _try_simple_index(ver, package, index, timeout),
            "simple 页直链不可用/解包/版本核验失败",
        ),
        (
            "pip_download",
            lambda: _fallback_pip_download(ver, package, index, timeout),
            "pip download 失败",
        ),
    ]

    notes: list[str] = []
    last_err = ""
    for m_name, fetcher, fail_label in tiers:
        try:
            filename = fetch_verify_place(fetcher, ver=ver, dest_path=dest_path)
        except catchable as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            notes.append(f"{fail_label}（{last_err}），尝试下一级")
            continue
        return FetchResult(
            dest=dest_path,
            version=ver,
            method=m_name,
            archive_name=filename,
            notes=notes,
        )

    if dest_existed_before and not dest_path.exists():
        dest_path.mkdir(parents=True, exist_ok=True)
    raise RuntimeError(f"所有 sdist 获取途径均失败（{package}=={ver}）：{last_err}")
