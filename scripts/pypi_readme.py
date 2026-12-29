"""PyPI README 预处理：相对链接/图片地址改写为 GitHub 绝对地址（原位执行）。

PyPI 渲染项目描述时不改写相对链接——README 里的 `docs/…`、`skills/…` 在仓库页面
可点，到了 PyPI 全是死链。publish 工作流在 `uv build` 前跑一次本脚本，只影响发布物；
仓库里的 README.md 保持相对链接（GitHub 渲染需要相对路径，工作树不脏）。

改写规则：
- 链接目标不以 http(s)://、mailto:、#、/ 开头的，前缀 GitHub blob 地址；图片
  `src`/`srcset` 属性同样处理，前缀 raw 地址（PyPI 加载图片要直链文件）。
- `<picture>` 深浅切换块整体替换为头像盘单图：PyPI 渲染白名单不含 picture/source，
  标签会被剥掉只剩内层 `<img>`，而黑色词标在 PyPI 深色主题下不可见；头像盘是
  实心圆＋白色 P，深浅底都可读。GitHub 上的仓库页不受影响（本脚本只动发布物）。
- 页内锚点与外链不动；围栏代码块（```）内一律不动。
- 幂等：绝对链接再次改写仍是自身。

用法：`python scripts/pypi_readme.py`（无参数＝改写仓库 README.md）。
"""

from __future__ import annotations

import re
from pathlib import Path

_REPO_BLOB = "https://github.com/joychin/procedo/blob/main"
_REPO_RAW = "https://github.com/joychin/procedo/raw/main"
_README = Path(__file__).resolve().parent.parent / "README.md"

# Markdown 行内链接：[label](target)。目标不含空格（GitHub 风格；本仓库 README 如此）。
_LINK = re.compile(r"\]\(([^)\s]+)\)")
# 图片地址属性：src/srcset（单候选；本仓库 README 的用法如此）。
_ATTR = re.compile(r'\b(src|srcset)="([^"\s]+)"')
_FENCE = re.compile(r"```.*?```", re.DOTALL)
_PICTURE = re.compile(r"<picture\b.*?</picture>", re.DOTALL)
_EXTERNAL = re.compile(r"^(https?://|mailto:|#|/)")

# PyPI 用头像盘替代 picture 块（见模块 docstring）。
_AVATAR_IMG = f'<img src="{_REPO_RAW}/docs/assets/logo-avatar.svg" alt="procedo" width="96">'


def _rewrite_segments(segment: str) -> str:
    def _link(match: re.Match[str]) -> str:
        target = match.group(1)
        if _EXTERNAL.match(target):
            return match.group(0)
        return f"]({_REPO_BLOB}/{target})"

    def _attr(match: re.Match[str]) -> str:
        target = match.group(2)
        if _EXTERNAL.match(target):
            return match.group(0)
        return f'{match.group(1)}="{_REPO_RAW}/{target}"'

    return _ATTR.sub(_attr, _LINK.sub(_link, segment))


def rewrite(text: str) -> str:
    """把 text 里的相对链接/图片地址改写为 GitHub 绝对地址（围栏代码块内不动）。"""
    text = _PICTURE.sub(_AVATAR_IMG, text)
    parts: list[str] = []
    last = 0
    for fence in _FENCE.finditer(text):
        parts.append(_rewrite_segments(text[last : fence.start()]))
        parts.append(fence.group(0))  # 代码块原样保留
        last = fence.end()
    parts.append(_rewrite_segments(text[last:]))
    return "".join(parts)


def main() -> int:
    original = _README.read_text(encoding="utf-8")
    rewritten = rewrite(original)
    _README.write_text(rewritten, encoding="utf-8")
    changed = sum(
        1
        for before, after in zip(original.splitlines(), rewritten.splitlines(), strict=False)
        if before != after
    )
    print(f"✓ README.md 相对链接已改写为 GitHub 绝对地址（改动 {changed} 行）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
