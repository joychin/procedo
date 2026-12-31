"""``procedo conformance`` 子命令组（只 import 本包，挂载由 procedo.cli.app 间接完成）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from procedo.contrib.conformance.config import load_config
from procedo.contrib.conformance.coverage import (
    PACKAGED_WORLD_DIR,
    verify_world_coverage,
)
from procedo.contrib.conformance.oracle_db import EngineOracle
from procedo.contrib.conformance.runner import run_conformance

app = typer.Typer(help="宿主契约套件：验证待办/动作/审批卡只消费引擎公开事实", no_args_is_help=True)


@app.command(name="run")
def run_cmd(
    config: Annotated[
        Path,
        typer.Option(..., "--config", "-c", exists=True, dir_okay=False, help="配置文件路径"),
    ],
    fmt: Annotated[str, typer.Option("--format", help="text 或 json")] = "text",
    output: Annotated[Path | None, typer.Option("--output", "-o", help="报告写入文件")] = None,
    world_check: Annotated[
        bool, typer.Option("--world-check", help="额外跑 world 覆盖守卫（仅 db 模式）")
    ] = False,
) -> None:
    """运行 13 条宿主契约判例（C1–C12、C14）；有失败或未豁免 unavailable 时退出码为 1。"""
    cfg = load_config(config)
    report = run_conformance(cfg)
    if world_check:
        if cfg.oracle.mode != "db":
            typer.echo("--world-check 仅支持 engine.mode=db（需明确数据库文件）", err=True)
            raise typer.Exit(code=2)
        wdir = Path(cfg.world.dir) if cfg.world.dir else PACKAGED_WORLD_DIR
        oracle = EngineOracle.for_db(cfg.oracle.db_file, wdir)
        try:
            oracle.deploy_world(wdir)
            report.meta["world_coverage"] = verify_world_coverage(oracle.engine)
        finally:
            oracle.close()

    payload = (
        json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
        if fmt == "json"
        else report.render_text()
    )
    if output is not None:
        output.write_text(payload + "\n", encoding="utf-8")
    typer.echo(payload)
    if not report.ok:
        raise typer.Exit(code=1)


@app.command(name="selftest")
def selftest_cmd() -> None:
    """BadHost 自检：8 个宿主坏味道开关全部被对应判例抓红（7 个精确 1 对 1 + C8/C12 双杀）。"""
    from procedo.contrib.conformance.badhost import run_badhost_selftest

    result = run_badhost_selftest()
    for switch, failed_ids in result["kills"].items():
        typer.echo(f"  {switch}: 打红 {failed_ids}")
    typer.echo(f"基线全绿={result['baseline_ok']}，自检结论={'通过' if result['ok'] else '未通过'}")
    if not result["ok"]:
        typer.echo(json.dumps(result["mismatches"], ensure_ascii=False, indent=2))
        raise typer.Exit(code=1)
