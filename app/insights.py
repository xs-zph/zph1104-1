"""读取数据分析模块的预计算产物。

Web 请求只加载 ``insights.json``（标准库 json），不加载 pandas、matplotlib，
也不访问原始 CSV。这样 Vercel/Serverless 的基础依赖保持不变，数据刷新由
``scripts/build_market_insights.py`` 离线完成。
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from app import config

SCHEMA_VERSION = 3
DEFAULT_PATH = config.BASE_DIR / "data" / "external" / "olist" / "processed" / "insights.json"

_LOCK = threading.Lock()
_CACHE: dict = {"path": None, "mtime_ns": None, "payload": None}


def _unavailable(reason: str) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "available": False,
        "reason": reason,
    }


def reset_cache() -> None:
    """测试或重建数据后清空进程内缓存。"""
    with _LOCK:
        _CACHE.update({"path": None, "mtime_ns": None, "payload": None})


def load(path: str | Path | None = None) -> dict:
    """返回 insights.json 内容；文件缺失或损坏时返回可展示的降级结构。"""
    target = Path(path or DEFAULT_PATH)
    try:
        stat = target.stat()
    except OSError:
        return _unavailable("尚未生成分析数据，请运行 scripts/build_market_insights.py")
    if not target.is_file():
        return _unavailable("分析数据路径不是文件")

    with _LOCK:
        if (
            _CACHE["path"] == str(target)
            and _CACHE["mtime_ns"] == stat.st_mtime_ns
            and _CACHE["payload"] is not None
        ):
            return _CACHE["payload"]

    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _unavailable("分析数据读取失败，请重新运行构建脚本")

    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        return _unavailable("分析数据版本不兼容，请重新运行构建脚本")

    result = dict(payload)
    result["available"] = True
    with _LOCK:
        _CACHE.update(
            {"path": str(target), "mtime_ns": stat.st_mtime_ns, "payload": result}
        )
    return result
