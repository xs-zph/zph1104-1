"""独立分类评测：调用真实分类器，或重放已保存的预测；不经过路由/RAG/数据库。"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.categories import CATEGORIES  # noqa: E402

DEFAULT_CASES = ROOT / "data" / "eval_classifier_cases.jsonl"
EXTRA_FIELDS = ("emotion", "emotion_intensity", "multi_intent")
UNKNOWN = "其他"
ERROR = "调用失败"
THRESHOLDS = (0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95)


def load_cases(path: Path = DEFAULT_CASES) -> list[dict]:
    """标签由人工定义，不从预测结果生成；拒绝重复 ID、文本和非法标签。"""
    cases, ids, inputs = [], set(), set()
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
        expected, history = case.get("expected"), case.get("history", [])
        if not isinstance(case.get("id"), str) or not case["id"].strip():
            raise ValueError(f"{location} 缺少有效 id")
        if not isinstance(case.get("text"), str) or not case["text"].strip():
            raise ValueError(f"{location} 缺少有效 text")
        if not isinstance(expected, dict) or expected.get("category") not in CATEGORIES:
            raise ValueError(f"{location} expected.category 必须是标准 7 类之一")
        if not isinstance(history, list) or any(
            not isinstance(h, dict) or h.get("role") not in ("user", "assistant")
            or not isinstance(h.get("content"), str) for h in history
        ):
            raise ValueError(f"{location} history 格式错误")
        if "emotion" in expected and expected["emotion"] not in ("负面", "中性", "正面"):
            raise ValueError(f"{location} emotion 格式错误")
        if "emotion_intensity" in expected and expected["emotion_intensity"] not in ("", "normal", "extreme"):
            raise ValueError(f"{location} emotion_intensity 格式错误")
        if "multi_intent" in expected and not isinstance(expected["multi_intent"], bool):
            raise ValueError(f"{location} multi_intent 必须是布尔值")
        input_key = (case["text"].strip(), json.dumps(history, ensure_ascii=False, sort_keys=True))
        if case["id"] in ids or input_key in inputs:
            raise ValueError(f"{location} 重复 id 或文本/上下文")
        ids.add(case["id"])
        inputs.add(input_key)
        cases.append(case)
    if not cases:
        raise ValueError(f"{path} 测试集为空")
    return cases


def evaluate(cases: list[dict], classify) -> dict:
    """classify(text, history) 注入点用于真实调用和保存结果的离线重放。"""
    labels = [*CATEGORIES, UNKNOWN, ERROR]
    matrix = {truth: dict.fromkeys(labels, 0) for truth in CATEGORIES}
    items = []
    for case in cases:
        started = perf_counter()
        try:
            prediction = classify(case["text"], case.get("history"))
            if not isinstance(prediction, dict) or not isinstance(prediction.get("category"), str):
                raise ValueError("invalid prediction")
            confidence = prediction.get("confidence")
            if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
                raise ValueError("invalid confidence")
            if not math.isfinite(confidence) or not 0 <= confidence <= 1:
                raise ValueError("invalid confidence")
            prediction = {**prediction, "confidence": float(confidence)}
            error = None
        except Exception as exc:  # noqa: BLE001
            # 错误正文可能携带请求信息或凭据，仅保留异常类型。
            prediction, error = None, type(exc).__name__
        expected = case["expected"]
        predicted_label = ERROR if error else prediction["category"]
        matrix[expected["category"]][predicted_label if predicted_label in labels else UNKNOWN] += 1
        failures = [field for field in ("category", *EXTRA_FIELDS)
                    if field in expected and (error or prediction.get(field) != expected[field])]
        items.append({
            "id": case["id"], "text": case["text"], "history": case.get("history", []),
            "expected": expected, "prediction": prediction, "error": error,
            "failed_fields": failures, "latency_ms": round((perf_counter() - started) * 1000, 1),
        })

    per_class = {}
    for label in CATEGORIES:
        support = sum(matrix[label].values())
        tp = matrix[label][label]
        predicted = sum(matrix[truth][label] for truth in CATEGORIES)
        precision, recall = tp / predicted if predicted else 0.0, tp / support if support else 0.0
        per_class[label] = {
            "support": support, "correct": tp, "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
        }
    correct = sum(matrix[label][label] for label in CATEGORIES)
    auxiliary = {}
    for field in EXTRA_FIELDS:
        annotated = [item for item in items if field in item["expected"]]
        field_correct = sum(field not in item["failed_fields"] for item in annotated)
        auxiliary[field] = {"total": len(annotated), "correct": field_correct,
                            "accuracy": round(field_correct / len(annotated), 4) if annotated else None}
    threshold_rows = []
    for threshold in THRESHOLDS:
        accepted = [item for item in items if item["prediction"]
                    and item["prediction"]["category"] in CATEGORIES
                    and item["prediction"]["confidence"] >= threshold]
        accepted_correct = sum("category" not in item["failed_fields"] for item in accepted)
        threshold_rows.append({
            "threshold": threshold, "accepted": len(accepted),
            "coverage": round(len(accepted) / len(items), 4),
            "accuracy": round(accepted_correct / len(accepted), 4) if accepted else None,
            "accepted_errors": len(accepted) - accepted_correct,
        })
    represented = [row for row in per_class.values() if row["support"]]
    return {
        "total": len(items), "correct": correct, "accuracy": round(correct / len(items), 4),
        "errors": sum(bool(item["error"]) for item in items),
        "macro_f1": round(sum(row["f1"] for row in represented) / len(represented), 4),
        "exact_match": round(sum(not item["failed_fields"] for item in items) / len(items), 4),
        "per_class": per_class, "confusion_matrix": matrix, "auxiliary": auxiliary,
        "thresholds": threshold_rows, "cases": items,
    }


def print_report(report: dict) -> None:
    print(f"分类准确率: {report['correct']}/{report['total']} ({report['accuracy']:.2%})，"
          f"Macro-F1: {report['macro_f1']:.4f}，调用失败: {report['errors']}")
    print("类别        样本数    Precision    Recall       F1")
    for label, row in report["per_class"].items():
        print(f"{label:<8} {row['support']:>4}      {row['precision']:.2%}     {row['recall']:.2%}     {row['f1']:.4f}")
    print("混淆矩阵（行=真实类别，列=预测类别）：")
    labels = list(report["confusion_matrix"][CATEGORIES[0]])
    print("列编号: " + " / ".join(f"{i + 1}={label}" for i, label in enumerate(labels)))
    for label, row in report["confusion_matrix"].items():
        print(f"{label}: " + " ".join(str(row[column]) for column in labels))
    for field, row in report["auxiliary"].items():
        if row["total"]:
            print(f"{field}: {row['correct']}/{row['total']} ({row['accuracy']:.2%})")
    print("置信度扫描（仅分类采纳率，不代表全链路自动处理/转人工比例）：")
    for row in report["thresholds"]:
        accuracy = f"{row['accuracy']:.2%}" if row["accuracy"] is not None else "N/A"
        print(f"T={row['threshold']:.2f}  采纳率={row['coverage']:.2%}  "
              f"采纳样本准确率={accuracy}  采纳错误数={row['accepted_errors']}")
    for item in report["cases"]:
        if item["failed_fields"]:
            predicted = item["prediction"]["category"] if item["prediction"] else ERROR
            print(f"[失败] {item['id']}: {item['text']} | "
                  f"真实={item['expected']['category']} 预测={predicted} "
                  f"字段={','.join(item['failed_fields'])}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=DEFAULT_CASES, help="人工标注的 JSONL 测试集")
    parser.add_argument("--predictions", type=Path, help="重放 --output 保存的报告，不调用模型")
    parser.add_argument("--output", type=Path, help="保存完整 JSON 报告和预测，用于比较/阈值重放")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    args = parser.parse_args()
    try:
        cases = load_cases(args.file)
        if args.predictions:
            saved = json.loads(args.predictions.read_text(encoding="utf-8"))
            predictions = {item["id"]: item for item in saved["cases"]}
            if len(predictions) != len(saved["cases"]) or set(predictions) != {case["id"] for case in cases}:
                raise ValueError("保存预测的 ID 与测试集不一致")
            for case in cases:
                item = predictions[case["id"]]
                if (item["text"] != case["text"] or item.get("history", []) != case.get("history", [])
                        or item["expected"] != case["expected"]):
                    raise ValueError(f"{case['id']} 的文本/历史/标签已变化，请重新评测")
            saved_by_input = {(item["text"], json.dumps(item.get("history", []), sort_keys=True)): item
                              for item in saved["cases"]}

            def classify(text, history):
                item = saved_by_input[(text, json.dumps(history or [], sort_keys=True))]
                if item["error"]:
                    raise RuntimeError("saved call failed")
                return item["prediction"]

            metadata = {**saved.get("metadata", {}), "mode": "replay"}
        else:
            from app.classifier import classify
            from app.config import Config
            from prompts.classify import SYSTEM_PROMPT

            if not (Config.LLM_API_KEY or Config.DEEPSEEK_API_KEY or Config.LLM_BASE_URL):
                raise ValueError("未配置模型；请配置 DEEPSEEK_API_KEY 或 LLM_*，或使用 --predictions")
            metadata = {"mode": "live", "model": Config.MODEL,
                        "prompt_sha256": hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest()}
        report = evaluate(cases, classify)
        report["metadata"] = {**metadata, "dataset_sha256": hashlib.sha256(args.file.read_bytes()).hexdigest()}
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
