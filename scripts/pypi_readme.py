"""PyPI README 预处理：Markdown 相对链接改写为 GitHub 绝对地址（原位执行）。

PyPI 渲染项目描述时不改写相对链接——README 里的 `docs/…`、`skills/…` 在仓库页面
可点，到了 PyPI 全是死链。publish 工作流在 `uv build` 前跑一次本脚本，只影响发布物；
仓库里的 README.md 保持相对链接（GitHub 渲染需要相对路径，工作树不脏）。

改写规则：链接目标不以 http(s)://、mailto:、# 开头的，前缀 GitHub blob 地址；
页内锚点与外链不动；围栏代码块（```）内一律不动。幂等：绝对链接再次改写仍是自身。

用法：`python scripts/pypi_readme.py`（无参数＝改写仓库 README.md）。
"""

from __future__ import annotations

import re
from pathlib import Path

_REPO_BLOB = "https://github.com/joychin/procedo/blob/main"
_README = Path(__file__).resolve().parent.parent / "README.md"

# Markdown 行内链接：[label](target)。目标不含空格（GitHub 风格；本仓库 README 如此）。
_LINK = re.compile(r"\]\(([^)\s]+)\)")
_FENCE = re.compile(r"```.*?```", re.DOTALL)


def rewrite(text: str) -> str:
    """把 text 里的相对链接改写为 GitHub blob 绝对地址（围栏代码块内不动）。"""

    def _sub(match: re.Match[str]) -> str:
        target = match.group(1)
        if re.match(r"^(https?://|mailto:|#)", target):
            return match.group(0)
        return f"]({_REPO_BLOB}/{target})"

    parts: list[str] = []
    last = 0
    for fence in _FENCE.finditer(text):
        parts.append(_LINK.sub(_sub, text[last : fence.start()]))
        parts.append(fence.group(0))  # 代码块原样保留
        last = fence.end()
    parts.append(_LINK.sub(_sub, text[last:]))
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
