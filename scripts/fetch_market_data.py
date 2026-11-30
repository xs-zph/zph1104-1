"""下载并校验数据分析模块使用的 Olist 公开数据。

用法：
    python scripts/fetch_market_data.py
    python scripts/fetch_market_data.py --verify-only
    python scripts/fetch_market_data.py --direct --force

数据来自 Olist 公开仓库（Kaggle 原始发布页标注 CC BY-NC-SA 4.0）。
脚本只下载 CSV，不执行数据目录中的任何文件；下载后按字节数、行数和
SHA-256 校验，并写入 manifest.json。
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analysis import dataset  # noqa: E402

USER_AGENT = "ai-ticket-analysis/1.0 (+https://github.com/olist/work-at-olist-data)"


def _download(url: str, target_dir: Path, timeout: int) -> tuple[Path, str]:
    """下载到同目录临时文件，避免半截文件污染 raw 目录。"""
    target_dir.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=str(target_dir), prefix=".download-", suffix=".part")
    digest = hashlib.sha256()
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=timeout) as response, open(
            descriptor, "wb"
        ) as handle:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
                digest.update(chunk)
        return Path(temporary), digest.hexdigest()
    except Exception:
        try:
            Path(temporary).unlink()
        except OSError:
            pass
        raise


def _looks_valid(path: Path, spec: dict) -> bool:
    if not path.is_file():
        return False
    if path.stat().st_size != spec["bytes"]:
        return False
    if dataset.csv_row_count(path) != spec["rows"]:
        return False
    return dataset.sha256_file(path) == spec["sha256"]


def _fetch_one(spec: dict, raw: Path, *, direct: bool, force: bool, timeout: int, retries: int) -> tuple[str, str]:
    destination = raw / spec["name"]
    if not force and _looks_valid(destination, spec):
        print(f"[skip] {spec['name']} 已存在且校验通过")
        return dataset.source_url(spec["name"]), ""

    urls = [dataset.source_url(spec["name"])]
    if not direct:
        urls.insert(0, dataset.proxy_url(spec["name"]))

    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        for url in urls:
            temporary = None
            try:
                print(f"[get ] {spec['name']} attempt={attempt} url={url}")
                temporary, digest = _download(url, raw, timeout)
                size = temporary.stat().st_size
                rows = dataset.csv_row_count(temporary)
                if size != spec["bytes"]:
                    raise ValueError(f"字节数不一致: {size} != {spec['bytes']}")
                if rows != spec["rows"]:
                    raise ValueError(f"行数不一致: {rows} != {spec['rows']}")
                if digest != spec["sha256"]:
                    raise ValueError("SHA-256 与清单不一致")
                temporary.replace(destination)
                mirror = "" if url == dataset.source_url(spec["name"]) else dataset.DATASET["proxy_base_url"]
                print(f"[ok  ] {spec['name']} bytes={size:,} rows={rows:,} sha256={digest[:16]}…")
                return url, mirror
            except Exception as error:  # noqa: BLE001 - 需要逐镜像回退
                last_error = error
                print(f"[warn] {spec['name']} 下载/校验失败: {error}")
                if temporary is not None:
                    try:
                        temporary.unlink()
                    except OSError:
                        pass
        if attempt < retries:
            time.sleep(min(2 * attempt, 6))
    raise RuntimeError(f"{spec['name']} 下载失败: {last_error}")


def main() -> int:
    parser = argparse.ArgumentParser(description="下载并校验 Olist 公开电商数据")
    parser.add_argument("--data-dir", default=None, help="数据目录，默认 data/external/olist")
    parser.add_argument("--force", action="store_true", help="忽略本地文件，重新下载")
    parser.add_argument("--direct", action="store_true", help="只访问 GitHub 原始地址，不走代理")
    parser.add_argument("--verify-only", action="store_true", help="只校验已下载文件")
    parser.add_argument("--timeout", type=int, default=120, help="单文件下载超时秒数")
    parser.add_argument("--retries", type=int, default=3, help="每个文件的尝试轮数")
    args = parser.parse_args()

    data_dir = Path(args.data_dir) if args.data_dir else dataset.default_data_dir()

    if args.verify_only:
        errors = dataset.verify_data(data_dir)
        if errors:
            print("校验失败：")
            for error in errors:
                print(f"- {error}")
            return 1
        manifest = dataset.load_manifest(data_dir) or {}
        print(
            f"校验通过：{len(manifest.get('files', []))} 个文件，"
            f"{manifest.get('totals', {}).get('rows', 0):,} 行"
        )
        return 0

    raw = dataset.raw_dir(data_dir)
    existing_manifest = dataset.load_manifest(data_dir) or {}
    existing_by_name = {item.get("name"): item for item in existing_manifest.get("files", [])}
    download_urls: dict[str, str] = {}
    mirrors: dict[str, str] = {}

    for spec in dataset.FILE_SPECS:
        url, mirror = _fetch_one(
            spec,
            raw,
            direct=args.direct,
            force=args.force,
            timeout=args.timeout,
            retries=max(1, args.retries),
        )
        download_urls[spec["name"]] = url
        mirrors[spec["name"]] = mirror or existing_by_name.get(spec["name"], {}).get("mirror_used", "")

    manifest = dataset.build_manifest(
        data_dir,
        downloaded_at=existing_manifest.get("retrieved_at")
        if not args.force and existing_manifest
        else datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        download_urls=download_urls,
        mirrors=mirrors,
    )
    dataset.write_json_atomic(dataset.manifest_path(data_dir), manifest)
    print(
        f"\nmanifest 已写入 {dataset.manifest_path(data_dir)}\n"
        f"文件 {manifest['totals']['files']} 个，合计 {manifest['totals']['bytes']:,} 字节，"
        f"{manifest['totals']['rows']:,} 行\n"
        "下一步：python scripts/build_market_insights.py"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
