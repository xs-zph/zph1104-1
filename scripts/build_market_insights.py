"""从 Olist 公开数据生成客服运营洞察、图表和报告。

用法：
    pip install -r requirements-analysis.txt
    python scripts/fetch_market_data.py
    python scripts/build_market_insights.py
    python scripts/build_market_insights.py --skip-charts

产物：
    data/external/olist/processed/insights.json    # Web 端读取
    reports/market-insights/report.md              # 分析报告
    reports/market-insights/figures/*.png          # 图表
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analysis import charts, dataset, report  # noqa: E402
from analysis.etl import load_and_prepare  # noqa: E402
from analysis.metrics import compute_insights  # noqa: E402


def _git_commit() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 Olist 数据分析报告和 Web 洞察")
    parser.add_argument("--data-dir", default=None, help="数据目录，默认 data/external/olist")
    parser.add_argument(
        "--report-dir",
        default=str(ROOT / "reports" / "market-insights"),
        help="报告输出目录",
    )
    parser.add_argument("--skip-charts", action="store_true", help="不生成 matplotlib 图表")
    args = parser.parse_args()

    data_dir = Path(args.data_dir) if args.data_dir else dataset.default_data_dir()
    report_dir = Path(args.report_dir)

    manifest = dataset.load_manifest(data_dir)
    if manifest is None:
        print(
            f"找不到数据清单 {dataset.manifest_path(data_dir)}。\n"
            "请先运行：python scripts/fetch_market_data.py",
            file=sys.stderr,
        )
        return 2

    try:
        prepared = load_and_prepare(data_dir)
    except FileNotFoundError as error:
        print(f"{error}\n请先运行：python scripts/fetch_market_data.py", file=sys.stderr)
        return 2

    insights = compute_insights(
        prepared,
        manifest,
        generated_at=None,
        git_commit=_git_commit(),
    )

    figures: list[str] = []
    if not args.skip_charts:
        try:
            figures = charts.generate_charts(insights, report_dir / "figures")
        except RuntimeError as error:
            print(f"[warn] 图表生成跳过：{error}")

    outputs = report.write_outputs(insights, data_dir, report_dir, figures)

    overview = insights["overview"]
    print("数据分析完成：")
    print(f"- 订单: {overview['orders']:,}，已签收: {overview['delivered']:,}")
    print(
        f"- 平均评分: {overview['avg_review_score']}，差评率: "
        f"{overview['low_score_rate'] * 100:.2f}%，延迟率: {overview['late_rate'] * 100:.2f}%"
    )
    peak = insights.get("monthly_summary", {}).get("peak") or {}
    if peak:
        print(f"- 旺季: {peak['month']}（{peak['orders']:,} 单）")
    print(f"- 洞察 JSON: {outputs['insights']}")
    print(f"- 分析报告: {outputs['report']}")
    if figures:
        print(f"- 图表: {len(figures)} 张（{report_dir / 'figures'}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
