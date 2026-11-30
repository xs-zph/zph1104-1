import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from app import classifier
from app.categories import CATEGORIES
from scripts.evaluate_classifier import ERROR, UNKNOWN, evaluate, load_cases, main


class ClassifierEvaluationTests(unittest.TestCase):
    def test_dataset_covers_all_categories_and_context(self):
        cases = load_cases()
        self.assertEqual(Counter(case["expected"]["category"] for case in cases),
                         Counter({label: 8 for label in CATEGORIES}))
        self.assertGreaterEqual(sum(bool(case.get("history")) for case in cases), 7)
        self.assertTrue(any(case["expected"].get("multi_intent") for case in cases))

    def test_metrics_count_wrong_unknown_and_failed_predictions(self):
        cases = [
            {"id": "1", "text": "a", "expected": {"category": "物流查询", "multi_intent": False}},
            {"id": "2", "text": "b", "expected": {"category": "物流查询"}},
            {"id": "3", "text": "c", "expected": {"category": "商品咨询"}},
            {"id": "4", "text": "d", "expected": {"category": "商品咨询"}},
        ]
        predictions = {
            "a": {"category": "物流查询", "confidence": 0.95, "multi_intent": False},
            "b": {"category": "商品咨询", "confidence": 0.9},
            "c": {"category": "自创类别", "confidence": 0.99},
        }

        def predict(text, history):
            if text == "d":
                raise RuntimeError("upstream failure")
            return predictions[text]

        report = evaluate(cases, predict)
        self.assertEqual(report["accuracy"], 0.25)
        self.assertEqual(report["errors"], 1)
        self.assertEqual(report["per_class"]["物流查询"]["recall"], 0.5)
        self.assertEqual(report["per_class"]["物流查询"]["precision"], 1.0)
        self.assertEqual(report["per_class"]["商品咨询"]["precision"], 0.0)
        self.assertEqual(report["confusion_matrix"]["商品咨询"][UNKNOWN], 1)
        self.assertEqual(report["confusion_matrix"]["商品咨询"][ERROR], 1)
        self.assertEqual(report["auxiliary"]["multi_intent"]["accuracy"], 1.0)
        threshold = next(row for row in report["thresholds"] if row["threshold"] == 0.9)
        self.assertEqual(threshold["accepted"], 2)
        self.assertEqual(threshold["coverage"], 0.5)
        self.assertEqual(threshold["accuracy"], 0.5)
        self.assertEqual(threshold["accepted_errors"], 1)

    def test_failed_calls_and_missing_auxiliary_fields_are_not_successes(self):
        case = {"id": "1", "text": "a", "expected": {"category": "商品咨询", "emotion": "中性"}}
        report = evaluate([case], lambda *_: {"category": "商品咨询", "confidence": 0.9})
        self.assertEqual(report["accuracy"], 1.0)
        self.assertEqual(report["exact_match"], 0.0)
        self.assertEqual(report["auxiliary"]["emotion"]["accuracy"], 0.0)
        for confidence in (float("nan"), float("inf"), True, -0.1, 1.1):
            with self.subTest(confidence=confidence):
                report = evaluate([case], lambda *_: {"category": "商品咨询", "confidence": confidence})
                self.assertEqual(report["errors"], 1)
                self.assertEqual(report["thresholds"][0]["accepted"], 0)

    def test_invalid_and_duplicate_dataset_is_rejected(self):
        valid = {"id": "1", "text": "a", "expected": {"category": "商品咨询"}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases.jsonl"
            for rows in ([], [valid, valid], [{**valid, "id": ""}],
                         [{**valid, "expected": {"category": "新类别"}}],
                         [{**valid, "expected": {"category": "商品咨询", "multi_intent": "false"}}]):
                with self.subTest(rows=rows):
                    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_cases(path)

    def test_replay_matches_metrics_and_rejects_changed_inputs(self):
        case = {"id": "1", "text": "怎么使用", "expected": {"category": "商品咨询"}}
        report = evaluate([case], lambda *_: {"category": "商品咨询", "confidence": 0.9})
        with tempfile.TemporaryDirectory() as directory:
            dataset, saved, replay = (Path(directory) / name for name in ("cases.jsonl", "saved.json", "replay.json"))
            dataset.write_text(json.dumps(case), encoding="utf-8")
            saved.write_text(json.dumps(report), encoding="utf-8")
            argv = ["evaluate_classifier", "--file", str(dataset), "--predictions", str(saved), "--output", str(replay)]
            with patch("sys.argv", argv), patch("builtins.print"), patch.object(classifier, "classify", side_effect=AssertionError("no live calls")):
                self.assertEqual(main(), 0)
                self.assertEqual(json.loads(replay.read_text(encoding="utf-8"))["accuracy"], report["accuracy"])
                dataset.write_text(json.dumps({**case, "text": "changed"}), encoding="utf-8")
                self.assertEqual(main(), 2)


class ClassifierOutputTests(unittest.TestCase):
    def classify_result(self, **overrides):
        result = {"category": "商品咨询", "confidence": 0.9, "reason": "使用咨询",
                  "emotion": "中性", "emotion_intensity": "", "multi_intent": False}
        result.update(overrides)
        with patch.object(classifier.llm, "complete", return_value=result):
            return classifier.classify("怎么用")

    def test_string_false_is_not_a_multi_intent(self):
        self.assertFalse(self.classify_result(multi_intent="false")["multi_intent"])
        self.assertTrue(self.classify_result(multi_intent="true")["multi_intent"])

    def test_non_negative_emotion_cannot_escalate_via_stray_extreme(self):
        self.assertEqual(self.classify_result(emotion="中性", emotion_intensity="extreme")["emotion_intensity"], "")
        self.assertEqual(self.classify_result(emotion="负面", emotion_intensity="extreme")["emotion_intensity"], "extreme")

    def test_invalid_confidence_or_category_cannot_be_accepted(self):
        self.assertEqual(self.classify_result(confidence=float("nan"))["confidence"], 0.0)
        self.assertEqual(self.classify_result(confidence=float("inf"))["confidence"], 0.0)
        self.assertEqual(self.classify_result(confidence=True)["confidence"], 0.0)
        result = self.classify_result(category="未定义", confidence=0.99)
        self.assertEqual(result["category"], "其他")
        self.assertEqual(result["confidence"], 0.0)

    def test_history_reaches_the_real_prompt_and_output_contract_is_preserved(self):
        history = [{"role": "user", "content": "机器坏了"}, {"role": "assistant", "content": "需要维修吗？"}]
        with patch.object(classifier.llm, "complete", return_value={"category": "售后维修", "confidence": 0.9}) as complete:
            result = classifier.classify("需要", history)
        self.assertIn("机器坏了", complete.call_args.kwargs["user"])
        self.assertIn("需要", complete.call_args.kwargs["user"])
        self.assertEqual(set(result), {"category", "confidence", "reason", "emotion", "emotion_intensity", "multi_intent"})


if __name__ == "__main__":
    unittest.main()
