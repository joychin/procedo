"""``procedo scaffold`` 与 ``procedo assets`` 子命令（挂载由 procedo.cli.app 动态完成）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from procedo.contrib.scaffold.apply import apply_project
from procedo.contrib.scaffold.assets import fetch_sdist
from procedo.contrib.scaffold.core import REFERENCE_EXAMPLES, check_project, create_project

app = typer.Typer(
    help="脚手架：生成、检查、按 E/H 归属快进（模板随 sdist 分发，不在 wheel）",
    no_args_is_help=True,
)
assets_app = typer.Typer(
    help="周边资产取用：按已装版本下载并解包 sdist（不安装、不进 site-packages）",
    no_args_is_help=True,
)

DEFAULT_INDEX = "https://pypi.org/simple"


@assets_app.callback()
def _assets_root() -> None:
    """周边资产取用根命令（保留 fetch 子命令层级）。"""


@app.command(name="new")
def new_cmd(
    target: Annotated[Path, typer.Argument(help="新项目目录")],
    template: Annotated[str, typer.Option("--template", help="模板名")] = "python-fastapi",
    from_dir: Annotated[
        Path | None,
        typer.Option("--from", help="解包后的 sdist 根目录（procedo assets fetch 产物）"),
    ] = None,
    with_items: Annotated[
        list[str] | None,
        typer.Option(
            "--with",
            "-w",
            help="附带项：todo-center / designer / org-directory / rest / web / mcp（可重复）",
        ),
    ] = None,
) -> None:
    """从模板生成项目骨架并写 .procedo/scaffold.lock.json。"""
    items: set[str] = set()
    for entry in with_items or []:
        for part in entry.split(","):
            items.add(part.strip())
    allowed = {"todo-center", "designer", *REFERENCE_EXAMPLES}
    unknown = items - allowed
    if unknown:
        typer.echo(f"未知 --with 项：{sorted(unknown)}（可选 {sorted(allowed)}）", err=True)
        raise typer.Exit(code=2)
    lock = create_project(
        target,
        template_name=template,
        from_dir=from_dir,
        with_todo_center="todo-center" in items,
        with_designer="designer" in items,
        with_examples=tuple(k for k in REFERENCE_EXAMPLES if k in items),
        index_url=DEFAULT_INDEX,
    )
    count = len(lock["files"])
    typer.echo(f"已生成项目：{Path(target).resolve()}（模板 {template}，文件 {count} 个）")
    typer.echo(f"锁文件：{Path(target).resolve() / '.procedo/scaffold.lock.json'}")
    for msg in lock.get("_messages", []):
        typer.echo(f"提示：{msg}")
    typer.echo("下一步：cd 进去后跑 pytest tests/test_conformance.py 或 procedo conformance run")


@app.command(name="check")
def check_cmd(
    project: Annotated[Path, typer.Argument(help="项目目录")] = Path("."),
    from_dir: Annotated[
        Path | None,
        typer.Option("--from", help="新版本 sdist 解包目录（不给则离线只查本地改动）"),
    ] = None,
    fmt: Annotated[str, typer.Option("--format", help="text 或 json")] = "text",
) -> None:
    """检查本地与上游差异：四态 + 上游新增 / 上游已删（离线只查本地改动）。"""
    rows = check_project(project, from_dir=from_dir)
    if fmt == "json":
        typer.echo(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    labels = {
        "unchanged": "未变",
        "upstream_changed": "上游变了",
        "local_modified": "本地已改",
        "conflict": "冲突",
        "upstream_added": "上游新增",
        "upstream_removed": "上游已删",
    }
    counts: dict[str, int] = dict.fromkeys(labels, 0)
    for r in rows:
        state = str(r["state"])
        counts[state] = counts.get(state, 0) + 1
        tag = labels.get(state, state)
        owner_tag = "E" if r["owner"] == "engine" else "H"
        extra = "（离线模式：上游未知）" if r["upstream_unknown"] else ""
        typer.echo(f"  [{owner_tag}] {tag}  {r['path']} {extra}")
    typer.echo(
        f"汇总：未变 {counts['unchanged']}，上游变了 {counts['upstream_changed']}，"
        f"本地已改 {counts['local_modified']}，冲突 {counts['conflict']}，"
        f"上游新增 {counts['upstream_added']}，上游已删 {counts['upstream_removed']}"
    )


@app.command(name="apply")
def apply_cmd(
    from_dir: Annotated[Path, typer.Option("--from", help="新版本 sdist 解包目录")],
    project: Annotated[Path, typer.Argument(help="项目目录")] = Path("."),
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="只打印将要快进的 E 文件与冲突 diff，不改盘")
    ] = False,
) -> None:
    """仅快进「上游变了且本地未动」的 E 文件；H 文件与冲突只报告并给 diff。"""
    try:
        result = apply_project(project, from_dir=from_dir, dry_run=dry_run)
    except (RuntimeError, FileNotFoundError) as exc:
        typer.echo(f"拒绝执行：{exc}", err=True)
        raise typer.Exit(code=2) from exc

    applied = result["fast_forwarded"] or result["would_fast_forward"]
    prefix = "将快进（dry-run）" if result["dry_run"] else "已快进"
    typer.echo(f"{prefix} E 文件 {len(applied)} 个：{applied}")
    for rel in result["local_modified_untouched"]:
        typer.echo(f"  [本地已改·未动] {rel}")
    unhandled_labels = {
        "conflict": "冲突",
        "upstream_changed": "上游变了·未快进",
        "upstream_added": "上游新增·未同步",
        "upstream_removed": "上游已删·未删除",
    }
    typer.echo(f"未快进冲突/未处理清单（{len(result['unhandled_conflicts'])} 个）：")
    for item in result["unhandled_conflicts"]:
        tag = unhandled_labels.get(item["state"], item["state"])
        typer.echo(f"  [{tag}] ({item['owner']}) {item['path']}")
        if item["diff"]:
            typer.echo(item["diff"])
    if not result.get("template_version_advanced", True) and not result["dry_run"]:
        tv = result["template_version"]
        typer.echo(f"提示：仍有未处理项，锁内模板版本保持 {tv}（已快进文件哈希已更新）")
    typer.echo(f"结束提示：现在跑 {result['next_step']}")


@assets_app.command(name="fetch")
def assets_fetch_cmd(
    dest: Annotated[Path, typer.Option("--dest", help="解包输出目录（须不存在或为空）")],
    version: Annotated[
        str, typer.Option("--version", help="procedo 版本（缺省取自身已装版本）")
    ] = "",
    index_url: Annotated[
        str, typer.Option("--index-url", help="PyPI 或内网镜像 simple 地址")
    ] = DEFAULT_INDEX,
) -> None:
    """下载并解包与引擎同版本的 sdist（只解包不安装；JSON API 失败自动回退）。"""
    try:
        res = fetch_sdist(dest, version=version or None, index_url=index_url)
    except Exception as exc:
        typer.echo(f"assets fetch 失败：{type(exc).__name__}: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for note in res.notes:
        typer.echo(f"提示：{note}")
    typer.echo(f"已解包 sdist（版本 {res.version}，途径 {res.method}）→ {res.dest}")
    typer.echo(f"归档文件：{res.archive_name}")
    typer.echo(f"生成项目示例：procedo scaffold new ./myapp --from {res.dest} --with todo-center")
