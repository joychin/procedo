"""版本号整数元组比较（tests 共用；字符串字典序会把 "10" 判成 <= "9"）。"""

from __future__ import annotations

__all__ = ["version_tuple"]


def version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))
