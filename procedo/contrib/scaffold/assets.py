"""周边资产 sdist 取用（``procedo assets fetch``）：只下载解包，绝不 pip install。"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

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


def _safe_extract(archive: Path, tmp_dir: Path) -> Path:
    """安全解包到 tmp_dir，返回 sdist 顶层源码目录（单层 wrapper 目录）。"""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    if archive.name.endswith((".tar.gz", ".tgz", ".tar")):
        with tarfile.open(archive, "r:*") as tf:
            tf.extractall(tmp_dir, filter="data")
    elif archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            for name in zf.namelist():
                p = Path(name)
                if p.is_absolute() or ".." in p.parts:
                    raise ValueError(f"压缩包含非法路径：{name}")
            zf.extractall(tmp_dir)
    else:
        raise ValueError(f"无法识别的 sdist 压缩格式：{archive.name}")

    children = [p for p in tmp_dir.iterdir() if p.is_dir() and not p.name.startswith(".")]
    if len(children) == 1 and (children[0] / "pyproject.toml").is_file():
        return children[0]
    if (tmp_dir / "pyproject.toml").is_file():
        return tmp_dir
    raise ValueError(f"解包结果不含预期 sdist 根目录（pyproject.toml 未找到）：{archive}")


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


class _SdistLinkParser(HTMLParser):
    """极简 PEP 503 simple 页解析：收集指向 sdist 压缩包的 <a href>。"""

    def __init__(self, filename_prefix: str) -> None:
        super().__init__()
        self.prefix = filename_prefix
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        for k, v in attrs:
            if k == "href" and v:
                fname = Path(urlparse(v).path).name
                if fname.startswith(self.prefix) and fname.endswith((".tar.gz", ".zip")):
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
    parser = _SdistLinkParser(f"{package}-{version}")
    parser.feed(html_text)
    if not parser.hrefs:
        raise ValueError(f"simple 页未找到 {package}-{version} 的 sdist 链接：{simple_url}")
    full_url = urljoin(simple_url, parser.hrefs[0])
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

    ``dest`` 已存在且非空时拒绝（防覆盖用户目录）。
    """
    ver = version or importlib.metadata.version(package)
    index = index_url or "https://pypi.org/simple"
    dest_path = Path(dest).resolve()
    if dest_path.exists() and (not dest_path.is_dir() or any(dest_path.iterdir())):
        raise FileExistsError(f"目标目录非空，拒绝覆盖：{dest_path}")

    notes: list[str] = []
    archive: Path | None = None
    method = "json_api"
    filename = ""
    try:
        archive, filename = _try_json_api(ver, package, index, timeout)
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        notes.append(f"JSON API 不可用（{type(exc).__name__}），回退 PEP 503 simple 页直链")
        method = "simple_index"
        try:
            archive, filename = _try_simple_index(ver, package, index, timeout)
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc2:
            notes.append(f"simple 页直链也不可用（{type(exc2).__name__}），回退 pip download")
            method = "pip_download"
            archive, filename = _fallback_pip_download(ver, package, index, timeout)

    assert archive is not None
    try:
        with tempfile.TemporaryDirectory(prefix="procedo_extract_") as tmp:
            src_root = _safe_extract(archive, Path(tmp) / "unpacked")
            if dest_path.exists():
                dest_path.rmdir()  # 空目录才允许到这里
            shutil.copytree(src_root, dest_path, dirs_exist_ok=False)
    finally:
        archive.unlink(missing_ok=True)

    return FetchResult(
        dest=dest_path,
        version=ver,
        method=method,
        archive_name=filename,
        notes=notes,
    )
