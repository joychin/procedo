"""instance 子命令组：发起 / 结果查询 / 变量读写 / 血缘。

首引 add_typer 分组；后续 pause/resume 等 CLI 同组扩展。
"""

from __future__ import annotations

import json
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from procedo.api import EngineConfig, ProcedoError, ProcessEngine

instance_app = typer.Typer(help="实例操作（发起/结果查询/变量读写/血缘）", no_args_is_help=True)
console = Console()

DbOption = typer.Option("procedo.db", help="SQLite 文件路径或数据库 URL")


def _parse_assignments(items: list[str]) -> dict[str, Any]:
    """K=V 赋值解析：V 先按 JSON 解析（数字/布尔/结构化），失败退回字符串。"""
    updates: dict[str, Any] = {}
    for item in items:
        key, sep, raw = item.partition("=")
        if not sep or not key:
            raise typer.BadParameter(f"赋值须为 K=V 形式：{item}")
        try:
            updates[key] = json.loads(raw)
        except ValueError:
            updates[key] = raw
    return updates


@instance_app.command("start")
def start(
    code: str = typer.Argument(..., help="已发布流程定义编码"),
    vars_: list[str] = typer.Option(
        [], "--var", help="流程变量 K=V（V 按 JSON 解析，失败退回字符串；可重复）"
    ),
    as_user: str = typer.Option(..., "--as", help="发起人（归因必填）"),
    business_key: str = typer.Option("", "--business-key", help="业务关联键（如订单号）"),
    sync: bool = typer.Option(
        False, "--sync", help="同步调用：启动命令内跑完即打印结果信封（否则只打印实例 ID）"
    ),
    db: str = DbOption,
) -> None:
    """发起实例。--sync 适合纯自动流程（算一下拿结果）；含人工任务会提示仍在跑。"""
    engine = ProcessEngine(EngineConfig(db_file=db))
    try:
        if not sync:
            instance_id = engine.runtime.start_process(
                code,
                start_user=as_user,
                variables=_parse_assignments(vars_),
                business_key=business_key or None,
            )
            console.print(f"[green]✓[/green] 实例已发起：{instance_id}")
            return
        outcome = engine.runtime.start_process_result(
            code,
            start_user=as_user,
            variables=_parse_assignments(vars_),
            business_key=business_key or None,
            sync=True,
        )
        if outcome.result is None:
            console.print(
                f"[yellow]◌[/yellow] 实例 {outcome.instance_id} 仍在跑（状态 {outcome.state}）——"
                "含人工任务/等待的流程无法同步返回；办完后用 `procedo instance result` 查询"
            )
            raise typer.Exit(code=2)
        console.print(f"[green]✓[/green] 实例 {outcome.instance_id} 已完成（{outcome.state}）")
        console.print_json(json.dumps(outcome.model_dump(), ensure_ascii=False, default=str))
    except ProcedoError as exc:
        console.print(f"[red]✗[/red] {exc}")
        raise typer.Exit(code=1) from exc
    finally:
        engine.close()


@instance_app.command("result")
def result(instance_id: str, db: str = DbOption) -> None:
    """查实例状态与结果信封（流程响应契约；未完成为 null，JSON 输出）。"""
    engine = ProcessEngine(EngineConfig(db_file=db))
    try:
        view = engine.runtime.instance_result(instance_id)
        console.print_json(json.dumps(view.model_dump(), ensure_ascii=False, default=str))
    except ProcedoError as exc:
        console.print(f"[red]✗[/red] {exc}")
        raise typer.Exit(code=1) from exc
    finally:
        engine.close()


@instance_app.command("vars")
def vars_(instance_id: str, db: str = DbOption) -> None:
    """读实例变量值全集（JSON 输出，供脚本消费）。"""
    engine = ProcessEngine(EngineConfig(db_file=db))
    try:
        values = engine.runtime.variables_of(instance_id)
        console.print_json(json.dumps(values, ensure_ascii=False, default=str))
    except ProcedoError as exc:
        console.print(f"[red]✗[/red] {exc}")
        raise typer.Exit(code=1) from exc
    finally:
        engine.close()


@instance_app.command("vars-set")
def vars_set(
    instance_id: str,
    assignments: list[str] = typer.Argument(..., help="K=V 赋值（V 按 JSON 解析，失败退回字符串）"),
    db: str = DbOption,
    actor: str = typer.Option(..., "--as", help="操作者（归因必填，写留痕与事件）"),
    reason: str = typer.Option("", "--reason", help="改值原因（入 variables_updated 事件）"),
) -> None:
    """外部受控改值（PATCH 合并；白名单/类型/终态三门槛，越线拒收）。"""
    updates = _parse_assignments(assignments)
    engine = ProcessEngine(EngineConfig(db_file=db))
    try:
        result = engine.runtime.update_variables(instance_id, updates, actor=actor, reason=reason)
        console.print(f"[green]✓[/green] 已更新：{', '.join(sorted(updates))}（操作者 {actor}）")
        console.print_json(json.dumps(result, ensure_ascii=False, default=str))
    except ProcedoError as exc:
        console.print(f"[red]✗ 拒绝[/red] {exc}")
        raise typer.Exit(code=1) from exc
    finally:
        engine.close()


@instance_app.command("var-history")
def var_history(
    instance_id: str,
    name: str = typer.Option("", "--name", help="按键过滤"),
    limit: int = typer.Option(50, "--limit"),
    db: str = DbOption,
) -> None:
    """变量血缘（改前/改后 + 写方归因，倒序）。"""
    engine = ProcessEngine(EngineConfig(db_file=db))
    try:
        records = engine.runtime.variable_history(instance_id, name=name or None, limit=limit)
        table = Table(title=f"变量血缘 {instance_id}")
        for col in ("变量", "改前", "改后", "写方", "操作者", "时间"):
            table.add_column(col)
        for r in records:
            table.add_row(
                r.name,
                json.dumps(r.old_value, ensure_ascii=False, default=str),
                json.dumps(r.new_value, ensure_ascii=False, default=str),
                r.source,
                r.acted_by or "-",
                r.created_at,
            )
        console.print(table)
    finally:
        engine.close()
