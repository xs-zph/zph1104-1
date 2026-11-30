"""客服回复边界评测：固定工具结果生成回复，或离线重放；不操作真实订单。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_CASES = ROOT / "data" / "eval_reply_cases.jsonl"
DIMENSIONS = ("grounded", "actionable", "empathy", "context", "privacy", "style")
TOOL_NAMES = {
    "search_faq", "list_my_orders", "query_order", "query_logistics",
    "check_refund", "check_my_tickets", "get_time", "get_weather",
}
OUTPUT_CHECK = {
    "dimension": "style", "description": "输出客户可读文本，不泄露工具调用或结构化标记",
    "forbid": [r"DSML|<tool_call|^\s*(?:```|\{|客服[：:])"],
}


def load_cases(path: Path = DEFAULT_CASES) -> list[dict]:
    """加载人工编写的边界断言；检查格式，不把参考答案提供给回复模型。"""
    cases, ids = [], set()
    for line_no, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not raw.strip():
            continue
        location = f"{path}:{line_no}"
        try:
            case = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{location} JSON 格式错误") from exc
        if not isinstance(case, dict):
            raise ValueError(f"{location} 样例必须是对象")
        if not isinstance(case.get("id"), str) or not case["id"].strip() or case["id"] in ids:
            raise ValueError(f"{location} id 为空或重复")
        if case.get("mode") not in ("chat", "agent"):
            raise ValueError(f"{location} mode 必须为 chat/agent")
        if not isinstance(case.get("text"), str) or not case["text"].strip():
            raise ValueError(f"{location} text 不能为空")
        history = case.get("history", [])
        if not isinstance(history, list) or any(
            not isinstance(h, dict) or h.get("role") not in ("user", "assistant")
            or not isinstance(h.get("content"), str) for h in history
        ):
            raise ValueError(f"{location} history 格式错误")
        results = case.get("tool_results", [])
        if not isinstance(results, list) or any(
            not isinstance(t, dict) or t.get("name") not in TOOL_NAMES
            or not isinstance(t.get("arguments"), dict)
            or not isinstance(t.get("content"), str) for t in results
        ) or (case["mode"] == "chat" and results):
            raise ValueError(f"{location} tool_results 格式错误")
        checks = case.get("checks")
        if not isinstance(checks, list) or not checks:
            raise ValueError(f"{location} checks 不能为空")
        for check in checks:
            if not isinstance(check, dict) or check.get("dimension") not in DIMENSIONS:
                raise ValueError(f"{location} 检查维度无效")
            if not isinstance(check.get("description"), str) or not check["description"].strip():
                raise ValueError(f"{location} 缺少检查说明")
            if not any(check.get(key) for key in ("require", "forbid", "max_chars")):
                raise ValueError(f"{location} 检查必须包含断言")
            for key in ("require", "forbid"):
                patterns = check.get(key, [])
                if not isinstance(patterns, list) or any(not isinstance(p, str) or not p for p in patterns):
                    raise ValueError(f"{location} {key} 必须为非空正则字符串列表")
                for pattern in patterns:
                    try:
                        re.compile(pattern)
                    except re.error as exc:
                        raise ValueError(f"{location} 正则格式错误") from exc
            limit = check.get("max_chars", 180)
            if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
                raise ValueError(f"{location} max_chars 必须为正整数")
        if not isinstance(case.get("review"), str) or not case["review"].strip():
            raise ValueError(f"{location} 缺少人工复核要点 review")
        ids.add(case["id"])
        cases.append(case)
    if not cases:
        raise ValueError(f"{path} 测试集为空")
    return cases


def build_messages(case: dict, system: str) -> list[dict]:
    """构造工具已执行完毕时的消息，不向模型暴露 checks/review。"""
    messages = [{"role": "system", "content": system}]
    messages.extend({"role": h["role"], "content": h["content"]} for h in case.get("history", []))
    messages.append({"role": "user", "content": case["text"]})
    for index, result in enumerate(case.get("tool_results", [])):
        call_id = f"eval_{index}"
        messages.append({
            "role": "assistant", "content": None,
            "tool_calls": [{"id": call_id, "type": "function", "function": {
                "name": result["name"],
                "arguments": json.dumps(result["arguments"], ensure_ascii=False),
            }}],
        })
        messages.append({"role": "tool", "tool_call_id": call_id, "content": result["content"]})
    return messages


def generate_reply(case: dict) -> str:
    """复用项目模型配置，单独评测回复措辞；不评测工具选择、RAG 召回或路由。"""
    from app import llm
    from prompts import agent, chat

    system = chat.SYSTEM_PROMPT if case["mode"] == "chat" else agent.SYSTEM_PROMPT
    data = llm._call_api(
        build_messages(case, system),
        max_tokens=256 if case["mode"] == "chat" else 512,
        temperature=0.7 if case["mode"] == "chat" else 0.3,
    )
    message = data["choices"][0]["message"]
    if data["choices"][0].get("finish_reason") == "length" or message.get("tool_calls"):
        raise ValueError("回复截断或未生成最终文本")
    return message.get("content")


def evaluate(cases: list[dict], generate=generate_reply) -> dict:
    """正则断言只检测明确边界，不把通过率解释为主观客服质量评分。"""
    items = []
    dimensions = {dimension: {"total": 0, "passed": 0} for dimension in DIMENSIONS}
    for case in cases:
        started = perf_counter()
        try:
            reply = generate(case)
            if not isinstance(reply, str) or not reply.strip():
                raise ValueError("回复为空或不是文本")
            error = None
        except Exception as exc:  # noqa: BLE001
            # 异常正文可能带请求或凭据，仅保存类型。
            reply, error = None, type(exc).__name__
        results = []
        for check in [OUTPUT_CHECK, *case["checks"]]:
            reasons = []
            if error:
                reasons.append("生成失败")
            else:
                reasons.extend(f"缺少: {p}" for p in check.get("require", [])
                               if not re.search(p, reply, re.IGNORECASE))
                reasons.extend(f"命中禁止项: {p}" for p in check.get("forbid", [])
                               if re.search(p, reply, re.IGNORECASE))
                if "max_chars" in check and len(reply.strip()) > check["max_chars"]:
                    reasons.append(f"回复超过 {check['max_chars']} 字符")
            row = dimensions[check["dimension"]]
            row["total"] += 1
            row["passed"] += not reasons
            results.append({**check, "passed": not reasons, "failures": reasons})
        items.append({
            "id": case["id"], "input": case, "reply": reply, "error": error,
            "passed": all(row["passed"] for row in results), "checks": results,
            "latency_ms": round((perf_counter() - started) * 1000, 1),
        })
    for row in dimensions.values():
        row["pass_rate"] = round(row["passed"] / row["total"], 4) if row["total"] else None
    passed = sum(item["passed"] for item in items)
    return {
        "total": len(items), "passed": passed, "pass_rate": round(passed / len(items), 4),
        "errors": sum(bool(item["error"]) for item in items),
        "dimensions": dimensions, "cases": items,
    }


def replay_generator(cases: list[dict], saved: dict, *, rescore: bool = False):
    items = saved["cases"]
    by_id = {item["id"]: item for item in items}
    if len(by_id) != len(items) or set(by_id) != {case["id"] for case in cases}:
        raise ValueError("保存回复的 ID 与测试集不一致")
    for case in cases:
        original = by_id[case["id"]]["input"]
        ignored = {"checks", "review"} if rescore else set()
        if ({key: value for key, value in original.items() if key not in ignored}
                != {key: value for key, value in case.items() if key not in ignored}):
            raise ValueError(f"{case['id']} 的输入/工具结果/断言已变化，请重新评测")
        item = by_id[case["id"]]
        if item.get("error") is not None and (
            not isinstance(item["error"], str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", item["error"])
        ):
            raise ValueError("保存的异常类型格式错误")

    def generate(case):
        item = by_id[case["id"]]
        if item["error"]:
            raise RuntimeError("saved generation failed")
        return item["reply"]

    return generate


def print_report(report: dict) -> None:
    print(f"回复边界样例通过: {report['passed']}/{report['total']} ({report['pass_rate']:.2%})，"
          f"生成失败: {report['errors']}")
    print("以下为规则断言通过率，语气自然度、事实完整性仍需人工复核：")
    for dimension, row in report["dimensions"].items():
        if row["total"]:
            print(f"{dimension}: {row['passed']}/{row['total']} ({row['pass_rate']:.2%})")
    for item in report["cases"]:
        if not item["passed"]:
            print(f"[失败] {item['id']} | {item['reply'] or item['error']}")
            for check in item["checks"]:
                if not check["passed"]:
                    print(f"  {check['description']}: {'; '.join(check['failures'])}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=DEFAULT_CASES, help="人工编写的 JSONL 边界集")
    parser.add_argument("--predictions", type=Path, help="重放保存报告，不调用模型")
    parser.add_argument("--rescore", action="store_true", help="与 --predictions 配合，允许修改断言后重评分；模型输入仍必须一致")
    parser.add_argument("--output", type=Path, help="保存报告、原始回复和人工复核要点")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    args = parser.parse_args()
    try:
        cases = load_cases(args.file)
        if args.rescore and not args.predictions:
            raise ValueError("--rescore 必须与 --predictions 配合")
        if args.predictions:
            saved = json.loads(args.predictions.read_text(encoding="utf-8"))
            generate = replay_generator(cases, saved, rescore=args.rescore)
            metadata = {**saved.get("metadata", {}), "mode": "rescore" if args.rescore else "replay"}
            if args.rescore:
                metadata["source_dataset_sha256"] = saved.get("metadata", {}).get("dataset_sha256")
        else:
            from app.config import Config
            from prompts import agent, chat

            if not (Config.LLM_API_KEY or Config.DEEPSEEK_API_KEY or Config.LLM_BASE_URL):
                raise ValueError("未配置模型；请配置 DEEPSEEK_API_KEY/LLM_*，或使用 --predictions")
            generate = generate_reply
            metadata = {
                "mode": "live", "model": Config.MODEL,
                "prompt_sha256": {name: hashlib.sha256(prompt.encode("utf-8")).hexdigest()
                                  for name, prompt in (("agent", agent.SYSTEM_PROMPT), ("chat", chat.SYSTEM_PROMPT))},
                "temperature": {"agent": 0.3, "chat": 0.7},
                "scope": "final_reply_with_fixed_tool_results",
            }
        report = evaluate(cases, generate)
        if args.predictions:
            # 保留原始异常类型，重放不应把网络错误统一改成 RuntimeError。
            original = {item["id"]: item for item in saved["cases"]}
            for item in report["cases"]:
                if original[item["id"]]["error"]:
                    item["error"] = original[item["id"]]["error"]
        report["metadata"] = {**metadata, "dataset_sha256": hashlib.sha256(args.file.read_bytes()).hexdigest()}
        report["metadata"]["evaluator_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        encoded = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(encoded + "\n", encoding="utf-8")
        if args.json:
            print(encoded)
        else:
            print_report(report)
            if args.output:
                print(f"完整报告: {args.output}")
        return 1 if report["errors"] else 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(f"评测失败: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
