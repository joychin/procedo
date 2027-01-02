"""Hatch sdist 自定义构建钩子：打包前确保 designer/dist-lib 已构建并强制纳入 sdist。

来源：batch-review-2026-12-31 F-P1-07——开放项 3 拍板 sdist 保留只读嵌入预构建产物，
但 dist-lib/ 在 designer/.gitignore 中且无构建钩子，干净 checkout 打出的 sdist 必缺文件。
本钩子在 sdist 构建时按需执行前端构建（本地有 node_modules 则离线 npm run build:lib，
否则先 npm ci），并用 force_include 绕过 gitignore 过滤。wheel 目标不触发。
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

HOOK_FILE_NAME = "hatch_sdist_hook.py"
LIB_FILES = (
    "designer/dist-lib/procedo-designer.es.js",
    "designer/dist-lib/procedo-designer.css",
    "designer/dist-lib/procedo-designer.es.d.ts",
    # 本地 npm 包 bundler 入口（bare react external，区别于 script 标签直开主产物）
    "designer/dist-lib/procedo-designer.pkg.es.js",
)
VENDOR_DIR = "designer/dist-lib/vendor"
VENDOR_ENTRY_NAMES = ("react.js", "jsx-runtime.js", "react-dom.js", "react-dom-client.js")


class CustomHook(BuildHookInterface):
    """sdist 专用：构建 dist-lib 并声明为强制包含产物。"""

    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        if self.target_name != "sdist":
            return
        root = Path(self.root)
        es_js = root / LIB_FILES[0]
        css = root / LIB_FILES[1]
        dts = root / LIB_FILES[2]
        vendor_dir = root / VENDOR_DIR
        vendor_files = sorted(vendor_dir.glob("*.js")) if vendor_dir.is_dir() else []
        complete = (
            es_js.is_file()
            and css.is_file()
            and dts.is_file()
            # 免构建入口 + 本地 npm 包 bundler 入口都在
            and (root / LIB_FILES[3]).is_file()
            # vendor 必须齐：react/jsx-runtime/react-dom/client 四入口 + hash chunk
            and all(any(f.name == name for f in vendor_files) for name in VENDOR_ENTRY_NAMES)
        )
        if not (complete and self._fresh(root, es_js, css, dts)):
            self._build_lib(root)
        vendor_dir = root / VENDOR_DIR
        vendor_files = sorted(vendor_dir.glob("*.js")) if vendor_dir.is_dir() else []
        force_include = build_data.setdefault("force_include", {})
        for rel in (*LIB_FILES, HOOK_FILE_NAME):
            force_include[str(root / rel)] = rel
        # vendor 产物文件名带 content hash（chunk-XXXX.js）：按构建后实况全量收集
        for path in vendor_files:
            rel = f"{VENDOR_DIR}/{path.name}"
            force_include[str(path)] = rel
        artifacts = build_data.setdefault("artifacts", [])
        for rel in (*LIB_FILES, *(f"{VENDOR_DIR}/{p.name}" for p in vendor_files)):
            if rel not in artifacts:
                artifacts.append(rel)

    @staticmethod
    def _fresh(root: Path, *outputs: Path) -> bool:
        oldest_output = min(p.stat().st_mtime for p in outputs)
        inputs = [
            root / "designer" / "package.json",
            root / "designer" / "vite.lib.config.ts",
            root / "designer" / "vite.pkg.config.ts",
            root / "designer" / "tsconfig.json",
            root / "designer" / "tsconfig.dts.json",
        ]
        for extra in ("designer/scripts", "designer/vendor-src"):
            extra_dir = root / extra
            if extra_dir.is_dir():
                inputs.extend(p for p in extra_dir.rglob("*") if p.is_file())
        src_dir = root / "designer" / "src"
        if src_dir.is_dir():
            inputs.extend(p for p in src_dir.rglob("*") if p.is_file())
        return all(not p.exists() or p.stat().st_mtime <= oldest_output for p in inputs)

    @staticmethod
    def _build_lib(root: Path) -> None:
        designer_dir = root / "designer"
        npm = shutil.which("npm")
        if npm is None:
            raise RuntimeError(
                "构建 sdist 需要生成 designer/dist-lib 预构建产物，但未找到 npm；"
                "请先安装 Node 或在已执行 `cd designer && npm ci && npm run build:lib` 的环境打包"
            )
        if not (designer_dir / "node_modules").is_dir():
            subprocess.run(
                [npm, "ci", "--no-audit", "--no-fund"],
                cwd=designer_dir,
                check=True,
                timeout=600,
            )
        subprocess.run(
            [npm, "run", "build:lib"],
            cwd=designer_dir,
            check=True,
            timeout=300,
        )
