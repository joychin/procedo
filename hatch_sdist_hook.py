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
)


class CustomHook(BuildHookInterface):
    """sdist 专用：构建 dist-lib 并声明为强制包含产物。"""

    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        if self.target_name != "sdist":
            return
        root = Path(self.root)
        es_js = root / LIB_FILES[0]
        css = root / LIB_FILES[1]
        if not (es_js.is_file() and css.is_file() and self._fresh(root, es_js, css)):
            self._build_lib(root)
        force_include = build_data.setdefault("force_include", {})
        for rel in (*LIB_FILES, HOOK_FILE_NAME):
            force_include[str(root / rel)] = rel
        artifacts = build_data.setdefault("artifacts", [])
        for rel in LIB_FILES:
            if rel not in artifacts:
                artifacts.append(rel)

    @staticmethod
    def _fresh(root: Path, es_js: Path, css: Path) -> bool:
        oldest_output = min(es_js.stat().st_mtime, css.stat().st_mtime)
        inputs = [
            root / "designer" / "package.json",
            root / "designer" / "vite.lib.config.ts",
            root / "designer" / "tsconfig.json",
        ]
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
