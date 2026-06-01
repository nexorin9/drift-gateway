"""
M6 CLI 接入层：Typer 命令行工具
"""
import json
import sys
from datetime import date
from pathlib import Path
from typing import Optional, List

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import print as rprint

from drift_gateway.core.intake import IntakeCoordinator, IntakeParseError
from drift_gateway.core.storage import (
    init_db,
    VersionSnapshotService,
    get_latest_catalog_snapshot,
    query_lineage,
)
from drift_gateway.core.detector import DriftDetector
from drift_gateway.core.router import SettlementRouter
from drift_gateway.core.lineage import LineageGenerator
from drift_gateway.models.schemas import DriftRecord
from drift_gateway.config import CONFIG, validate_config

app = typer.Typer(help="drift-gateway CLI - 医保编码版本漂移治理网关")
console = Console()


@app.command()
def intake(
    catalog: Optional[Path] = typer.Option(None, "--catalog", "-c", help="医保目录 JSON 文件路径"),
    his_snapshot: Optional[Path] = typer.Option(None, "--his-snapshot", "-h", help="HIS 药品字典快照路径"),
    lis_mapping: Optional[Path] = typer.Option(None, "--lis-mapping", "-l", help="LIS 检验项目关联表路径"),
    bulk: Optional[Path] = typer.Option(None, "--bulk", "-b", help="批量摄入目录（扫描所有 *snapshot*.json）"),
    dry_run: bool = typer.Option(False, "--dry-run", help="仅解析不写入数据库"),
) -> None:
    """摄入医保目录、HIS快照、LIS关联表数据"""
    typer.echo("drift-gateway intake start...")

    # 初始化数据库
    if not dry_run:
        init_db()

    # 批量模式
    if bulk:
        if not bulk.exists():
            typer.echo(f"[ERROR] Bulk directory not found: {bulk}", err=True)
            raise typer.Exit(1)
        snapshot_files = list(bulk.glob("*snapshot*.json"))
        if not snapshot_files:
            typer.echo(f"[WARN] No *snapshot*.json files found in {bulk}", err=True)
        for sf in snapshot_files:
            typer.echo(f"  Processing: {sf.name}")
            # 根据文件名判断类型
            name_lower = sf.name.lower()
            if "his" in name_lower or "drug" in name_lower:
                coordinator = IntakeCoordinator()
                try:
                    result = coordinator.intake(his_snapshot_path=sf)
                    typer.echo(f"    HIS entries: {len(result.his_entries)}, errors: {len(result.parse_errors)}")
                except IntakeParseError as e:
                    typer.echo(f"    [ERROR] {e}", err=True)
            elif "lis" in name_lower or "mapping" in name_lower:
                coordinator = IntakeCoordinator()
                try:
                    result = coordinator.intake(lis_mapping_path=sf)
                    typer.echo(f"    LIS entries: {len(result.lis_entries)}, errors: {len(result.parse_errors)}")
                except IntakeParseError as e:
                    typer.echo(f"    [ERROR] {e}", err=True)
            else:
                # 默认当目录处理
                coordinator = IntakeCoordinator()
                try:
                    result = coordinator.intake(catalog_path=sf)
                    typer.echo(f"    Catalog entries: {len(result.catalog_entries)}, errors: {len(result.parse_errors)}")
                except IntakeParseError as e:
                    typer.echo(f"    [ERROR] {e}", err=True)
        typer.echo(f"Bulk intake completed. Processed {len(snapshot_files)} files.")
        return

    # 单文件模式
    if not catalog and not his_snapshot and not lis_mapping:
        typer.echo("[ERROR] Please specify at least one data source: --catalog, --his-snapshot, or --lis-mapping", err=True)
        raise typer.Exit(1)

    coordinator = IntakeCoordinator()
    try:
        result = coordinator.intake(
            catalog_path=catalog,
            his_snapshot_path=his_snapshot,
            lis_mapping_path=lis_mapping,
        )
    except IntakeParseError as e:
        typer.echo(f"[ERROR] Parse error: {e}", err=True)
        raise typer.Exit(1)

    if result.parse_errors:
        typer.echo(f"[WARN] {len(result.parse_errors)} parse errors:")
        for err in result.parse_errors:
            typer.echo(f"  [{err['source']}] {err['error']}")

    typer.echo(f"Catalog entries: {len(result.catalog_entries)}")
    typer.echo(f"HIS entries: {len(result.his_entries)}")
    typer.echo(f"LIS entries: {len(result.lis_entries)}")

    if dry_run:
        typer.echo("[DRY-RUN] No data written to database.")
        return

    # 写入数据库
    service = VersionSnapshotService()
    if result.catalog_entries:
        snap_id = service.save_catalog_snapshot(result.catalog_entries, "snapshot")
        typer.echo(f"Catalog snapshot saved: {snap_id}")
    if result.his_entries:
        snap_id = service.save_his_snapshot(result.his_entries, "snapshot")
        typer.echo(f"HIS snapshot saved: {snap_id}")
    if result.lis_entries:
        snap_id = service.save_lis_snapshot(result.lis_entries, "snapshot")
        typer.echo(f"LIS snapshot saved: {snap_id}")

    typer.echo("intake completed.")


def _parse_date(date_str: str) -> Optional[date]:
    """Parse date string in YYYY-MM-DD format."""
    if not date_str:
        return None
    from datetime import datetime
    try:
        return datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        typer.echo(f"[ERROR] Invalid date format: {date_str}. Use YYYY-MM-DD.", err=True)
        raise typer.Exit(1)


@app.command()
def check(
    code: str = typer.Option(..., "--code", "-c", help="要检查的医保编码"),
    date: Optional[str] = typer.Option(None, "--date", "-d", help="结算日期 (YYYY-MM-DD)"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="输出详细漂移信息"),
    export: Optional[Path] = typer.Option(None, "--export", help="导出 JSON 格式漂移详情到指定路径"),
    export_format: str = typer.Option("json", "--export-format", help="导出格式: json|html"),
) -> None:
    """检查指定编码的漂移状态"""
    check_date = _parse_date(date) if date else None
    # 初始化数据库
    init_db()

    service = VersionSnapshotService()
    detector = DriftDetector(threshold=CONFIG.DRIFT_THRESHOLD)
    router = SettlementRouter()

    # 获取最新目录快照
    latest = get_latest_catalog_snapshot()
    if not latest:
        typer.echo("[ERROR] No catalog snapshot found. Please run intake first.", err=True)
        raise typer.Exit(1)

    # 查询 lineage
    lineage_nodes = query_lineage(code)

    # 检测漂移
    drifts = detector.compute_catalog_drift([], latest.entries)
    code_drift = next((d for d in drifts if d.code == code), None)

    if code_drift:
        level_info = f"[{code_drift.level.upper()}]"
        typer.echo(f"{level_info} Code {code}: {code_drift.drift_type}")
        typer.echo(f"  His value: {code_drift.his_value}")
        typer.echo(f"  Catalog value: {code_drift.catalog_value}")

        if verbose:
            # 输出完整漂移链
            typer.echo("  Full drift chain:")
            typer.echo(f"    drift_type: {code_drift.drift_type}")
            typer.echo(f"    level: {code_drift.level}")
            typer.echo(f"    detected_at: {code_drift.detected_at}")
            if check_date:
                route = router.resolve_route(code, [code_drift], check_date)
                typer.echo(f"    routing decision: {route.route}")
                typer.echo(f"    confidence: {route.confidence}")
                typer.echo(f"    reason: {route.reason}")
    else:
        typer.echo(f"[OK] Code {code}: no drift detected")

    if lineage_nodes:
        typer.echo(f"Lineage nodes: {len(lineage_nodes)}")
        if verbose:
            for node in lineage_nodes:
                typer.echo(f"  {node.version} @ {node.timestamp} ({node.source})")

    # 导出
    if export:
        export_data = {
            "code": code,
            "drift": code_drift.model_dump(mode='json') if code_drift else None,
            "lineage": [n.model_dump(mode='json') for n in lineage_nodes],
        }
        export_path = Path(export)
        with open(export_path, "w", encoding="utf-8") as f:
            json.dump(export_data, f, ensure_ascii=False, indent=2)
        typer.echo(f"Exported to {export_path}")

    typer.echo("check completed.")


@app.command()
def report(
    format: str = typer.Option("json", "--format", "-f", help="报告格式: json|html"),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="输出文件路径"),
    include_lineage: bool = typer.Option(False, "--include-lineage", help="包含版本 lineage"),
    interactive: bool = typer.Option(False, "--interactive", help="交互式表格展示（rich）"),
) -> None:
    """生成对齐状态报告"""
    # 初始化数据库
    init_db()

    service = VersionSnapshotService()
    latest = get_latest_catalog_snapshot()

    if not latest:
        typer.echo("[ERROR] No catalog snapshot found. Please run intake first.", err=True)
        raise typer.Exit(1)

    report_data = service.create_alignment_report()
    drifts = service.get_all_drift_events()

    if interactive:
        table = Table(title=f"漂移摘要 - 共 {len(drifts)} 条记录")
        table.add_column("编码", style="cyan")
        table.add_column("类型", style="magenta")
        table.add_column("级别", style="yellow")
        table.add_column("时间", style="green")

        for d in drifts[:20]:  # 只显示前20条
            table.add_row(
                d.get("code", ""),
                d.get("drift_type", ""),
                d.get("level", ""),
                d.get("detected_at", "")[:19] if d.get("detected_at") else "",
            )
        console.print(table)

        if len(drifts) > 20:
            typer.echo(f"... and {len(drifts) - 20} more records")

        # 点击查看详情
        if drifts:
            typer.echo("\nUse --code flag with check command for details on specific code.")
        return

    # JSON 报告
    report_dict = report_data.model_dump(mode='json')

    if include_lineage:
        # 收集所有编码的 lineage
        codes = list(set(d.get("code") for d in drifts if d.get("code")))
        lineages = {}
        for code in codes:
            nodes = query_lineage(code)
            lineages[code] = [n.model_dump(mode='json') for n in nodes]
        report_dict["lineages"] = lineages

    if output:
        output_path = Path(output)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report_dict, f, ensure_ascii=False, indent=2)
        typer.echo(f"Report saved to {output_path}")
    else:
        typer.echo(json.dumps(report_dict, ensure_ascii=False, indent=2))

    typer.echo("report completed.")


@app.command()
def serve(
    host: str = typer.Option(CONFIG.HOST, "--host", help="服务监听地址"),
    port: int = typer.Option(CONFIG.PORT, "--port", help="服务监听端口"),
    log_file: Optional[Path] = typer.Option(None, "--log-file", help="日志文件路径"),
    daemon: bool = typer.Option(False, "--daemon", help="后台运行"),
) -> None:
    """启动 drift-gateway API 服务"""
    import subprocess
    import os
    import signal

    if daemon:
        pid_file = Path("data/drift_gateway.pid")
        pid_file.parent.mkdir(parents=True, exist_ok=True)

        # 检查是否已有进程在运行
        if pid_file.exists():
            old_pid = int(pid_file.read_text().strip())
            try:
                os.kill(old_pid, 0)
                typer.echo(f"[WARN] Process {old_pid} already running. Use stop to terminate first.")
                raise typer.Exit(1)
            except ProcessLookupError:
                pass

        # 启动后台进程
        log_args = []
        if log_file:
            log_args = ["--log-file", str(log_file)]

        cmd = [
            sys.executable, "-m", "uvicorn",
            "drift_gateway.api.routes:app",
            "--host", host,
            "--port", str(port),
        ] + log_args

        with open(log_file or "data/drift_gateway.log", "a") as logf:
            proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT)

        pid_file.write_text(str(proc.pid))
        typer.echo(f"drift-gateway started as daemon, PID: {proc.pid}")
        typer.echo(f"PID file: {pid_file}")
    else:
        # 前台运行
        typer.echo(f"Starting drift-gateway API server...")
        typer.echo(f"  Host: {host}")
        typer.echo(f"  Port: {port}")
        typer.echo(f"  Docs: http://{host}:{port}/docs")

        # 验证配置
        errors = validate_config()
        if errors:
            typer.echo("[WARN] Configuration issues:")
            for e in errors:
                typer.echo(f"  - {e}")

        # 使用 uvicorn 直接运行
        import uvicorn
        uvicorn.run(
            "drift_gateway.api.routes:app",
            host=host,
            port=port,
            reload=False,
        )


@app.command()
def stop(
    pid_file: Path = typer.Option(Path("data/drift_gateway.pid"), "--pid-file", help="PID 文件路径"),
) -> None:
    """停止后台运行的 drift-gateway 服务"""
    if not pid_file.exists():
        typer.echo(f"[ERROR] PID file not found: {pid_file}", err=True)
        raise typer.Exit(1)

    pid = int(pid_file.read_text().strip())
    try:
        os.kill(pid, signal.SIGTERM)
        typer.echo(f"Terminated process {pid}")
        pid_file.unlink()
    except ProcessLookupError:
        typer.echo(f"[WARN] Process {pid} not found. Cleaning up PID file.")
        pid_file.unlink()
    except PermissionError:
        typer.echo(f"[ERROR] Permission denied to kill process {pid}", err=True)
        raise typer.Exit(1)


def render_drift_table(drifts: List[DriftRecord]) -> Table:
    """Render drift records as a rich Table."""
    table = Table(title=f"漂移摘要 - 共 {len(drifts)} 条记录")
    table.add_column("编码", style="cyan", no_wrap=True)
    table.add_column("漂移类型", style="magenta")
    table.add_column("级别", style="yellow")
    table.add_column("HIS值", style="blue")
    table.add_column("目录值", style="green")
    table.add_column("检测时间", style="white")

    for d in drifts:
        table.add_row(
            d.code,
            d.drift_type,
            f"[{d.level.upper()}]",
            str(d.his_value) if d.his_value is not None else "-",
            str(d.catalog_value) if d.catalog_value is not None else "-",
            d.detected_at.strftime("%Y-%m-%d %H:%M:%S") if d.detected_at else "-",
        )
    return table


def render_drift_detail(drift: DriftRecord) -> Panel:
    """Render a single drift record as a rich Panel."""
    from rich.markdown import Markdown

    content = f"""
**编码**: `{drift.code}`
**漂移类型**: `{drift.drift_type}`
**级别**: `[{drift.level.upper()}]`

**HIS值**: `{drift.his_value}`
**目录值**: `{drift.catalog_value}`

**检测时间**: `{drift.detected_at.strftime("%Y-%m-%d %H:%M:%S") if drift.detected_at else "-"}`
"""
    return Panel(content.strip(), title="漂移详情", border_style="blue")


if __name__ == "__main__":
    app()