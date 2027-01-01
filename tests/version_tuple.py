"""版本号整数元组比较（tests 共用；字符串字典序会把 "10" 判成 <= "9"）。"""

from __future__ import annotations

__all__ = ["api_version_satisfies", "version_tuple"]


def version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def api_version_satisfies(required: str, actual: str) -> bool:
    """插件声明的门面版本 ``required`` 能否跑在门面 ``actual`` 上。

    主版本必须相同：major＝破坏性变更（删 / 改名符号），门面升 major 后旧声明一律视为
    **未验证**——不能靠 ``required <= actual`` 放过（那会让 2.0 的声明在 3.0 的门面上永远绿，
    守卫形同虚设），必须逐一升级声明。同主版本内声明不得高于门面（minor 只增符号）。
    """
    try:
        required_parts, actual_parts = version_tuple(required), version_tuple(actual)
    except ValueError:  # 不是点分整数（"" / "3.x"）＝不兼容，守卫红灯而不是炸
        return False
    return required_parts[0] == actual_parts[0] and required_parts <= actual_parts
