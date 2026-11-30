"""Olist 公开电商数据集的来源、文件清单与完整性校验。

设计原则：
  1. 只使用 Python 标准库，不加载 pandas，也不执行下载文件中的任何代码。
  2. 每个文件记录公开 URL、字节数、行数和 SHA-256，报告里可逐项复核。
  3. 原始数据下载到独立目录；脚本位于 ``scripts/``，不把数据目录加入
     ``sys.path``，避免误执行数据目录中的同名模块。

数据来源：
  - 镜像仓库：https://github.com/olist/work-at-olist-data
  - 原始发布页：https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce
  - 许可证：镜像仓库 MIT；Kaggle 数据页 CC BY-NC-SA 4.0（非商业使用）
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 3

DATASET = {
    "name": "Brazilian E-Commerce Public Dataset by Olist",
    "publisher": "Olist",
    "homepage": "https://github.com/olist/work-at-olist-data",
    "kaggle_url": "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce",
    "license": "镜像仓库 MIT License；原始 Kaggle 数据集 CC BY-NC-SA 4.0",
    "license_url": "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce",
    "description": (
        "2016-09 至 2018-10 巴西电商平台的脱敏订单、商品、支付和评价数据，"
        "由 Olist 公开发布，常用于电商分析和客服体验研究。"
    ),
    "raw_base_url": (
        "https://raw.githubusercontent.com/olist/work-at-olist-data/master/datasets"
    ),
    "proxy_base_url": "https://gh-proxy.com/",
    "citation": "Olist, Brazilian E-Commerce Public Dataset (2016-2018).",
}

# 行数、字节数和 SHA-256 在 2026-11-23 首次下载时核验；上游若更新，脚本会
# 明确报错而不是静默接受变化的数据。
FILE_SPECS = (
    {
        "name": "olist_orders_dataset.csv",
        "table": "orders",
        "description": "订单主表：状态、购买时间、签收时间、预计送达时间",
        "bytes": 17_654_914,
        "rows": 99_441,
        "sha256": "8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf",
    },
    {
        "name": "olist_order_reviews_dataset.csv",
        "table": "order_reviews",
        "description": "订单评价：1-5 分、评价标题/正文、评价时间",
        "bytes": 14_451_670,
        "rows": 99_224,
        "sha256": "012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7",
    },
    {
        "name": "olist_order_items_dataset.csv",
        "table": "order_items",
        "description": "订单商品明细：商品、卖家、单价、运费",
        "bytes": 15_007_623,
        "rows": 112_650,
        "sha256": "4f6abdbbc94036d0df4a76fa0520c072e31a40119d70f7f370fba1e2285d2bcb",
    },
    {
        "name": "olist_products_dataset.csv",
        "table": "products",
        "description": "商品主表：品类、重量、尺寸等",
        "bytes": 2_379_446,
        "rows": 32_951,
        "sha256": "3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc",
    },
    {
        "name": "product_category_name_translation.csv",
        "table": "category_translation",
        "description": "葡萄牙语商品品类到英语品类的映射",
        "bytes": 2_613,
        "rows": 71,
        "sha256": "a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278",
    },
    {
        "name": "olist_customers_dataset.csv",
        "table": "customers",
        "description": "客户表：客户编号、城市、州、邮编前缀",
        "bytes": 8_562_270,
        "rows": 99_441,
        "sha256": "c26c17f59f3027a6a0dbeb8f1fa373c38f3323ecc84f225a8f4820e5bb288df8",
    },
    {
        "name": "olist_order_payments_dataset.csv",
        "table": "order_payments",
        "description": "支付明细：支付方式、分期数、支付金额",
        "bytes": 5_647_783,
        "rows": 103_886,
        "sha256": "61674868ed7b872aac3dcd95bf774448a88f6426b183f21be55f75af021ffdec",
    },
)

FILE_BY_NAME = {item["name"]: item for item in FILE_SPECS}


def default_data_dir() -> Path:
    """项目内默认数据目录：data/external/olist。"""
    return Path(__file__).resolve().parent.parent / "data" / "external" / "olist"


def raw_dir(data_dir: str | Path | None = None) -> Path:
    return Path(data_dir or default_data_dir()) / "raw"


def processed_dir(data_dir: str | Path | None = None) -> Path:
    return Path(data_dir or default_data_dir()) / "processed"


def manifest_path(data_dir: str | Path | None = None) -> Path:
    return Path(data_dir or default_data_dir()) / "manifest.json"


def source_url(filename: str) -> str:
    return f"{DATASET['raw_base_url']}/{filename}"


def proxy_url(filename: str) -> str:
    return f"{DATASET['proxy_base_url']}{source_url(filename)}"


def sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def csv_row_count(path: str | Path) -> int:
    """按 CSV 记录数统计行数（能正确处理带换行的引号字段）。"""
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return max(0, sum(1 for _ in csv.reader(handle)) - 1)


def build_file_record(
    path: str | Path,
    spec: dict,
    *,
    download_url: str | None = None,
    mirror_used: str | None = None,
) -> dict:
    path = Path(path)
    return {
        "name": spec["name"],
        "table": spec["table"],
        "description": spec["description"],
        "url": source_url(spec["name"]),
        "download_url": download_url or source_url(spec["name"]),
        "mirror_used": mirror_used or "",
        "bytes": path.stat().st_size,
        "rows": csv_row_count(path),
        "sha256": sha256_file(path),
    }


def build_manifest(
    data_dir: str | Path | None = None,
    *,
    downloaded_at: str | None = None,
    download_urls: dict[str, str] | None = None,
    mirrors: dict[str, str] | None = None,
) -> dict:
    """读取 raw 目录中的 7 个文件，生成带完整性信息的 manifest。"""
    data_dir = Path(data_dir or default_data_dir())
    raw = raw_dir(data_dir)
    download_urls = download_urls or {}
    mirrors = mirrors or {}
    files = []
    for spec in FILE_SPECS:
        path = raw / spec["name"]
        if not path.is_file():
            raise FileNotFoundError(f"缺少数据文件: {path}")
        files.append(
            build_file_record(
                path,
                spec,
                download_url=download_urls.get(spec["name"]),
                mirror_used=mirrors.get(spec["name"]),
            )
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "dataset": dict(DATASET),
        "retrieved_at": downloaded_at
        or datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "files": files,
        "totals": {
            "files": len(files),
            "bytes": sum(item["bytes"] for item in files),
            "rows": sum(item["rows"] for item in files),
        },
    }


def write_json_atomic(path: str | Path, payload: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def load_manifest(data_dir: str | Path | None = None) -> dict | None:
    path = manifest_path(data_dir)
    if not path.is_file():
        return None
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def verify_data(data_dir: str | Path | None = None) -> list[str]:
    """按 manifest 校验原始文件的大小、行数和 SHA-256，返回错误列表。"""
    data_dir = Path(data_dir or default_data_dir())
    manifest = load_manifest(data_dir)
    if manifest is None:
        return [f"找不到 manifest: {manifest_path(data_dir)}"]
    errors: list[str] = []
    raw = raw_dir(data_dir)
    for item in manifest.get("files", []):
        path = raw / item["name"]
        if not path.is_file():
            errors.append(f"缺少文件: {item['name']}")
            continue
        size = path.stat().st_size
        if size != item.get("bytes"):
            errors.append(f"字节数不一致: {item['name']} ({size} != {item.get('bytes')})")
        rows = csv_row_count(path)
        if rows != item.get("rows"):
            errors.append(f"行数不一致: {item['name']} ({rows} != {item.get('rows')})")
        digest = sha256_file(path)
        if digest != item.get("sha256"):
            errors.append(f"SHA-256 不一致: {item['name']}")
    return errors
