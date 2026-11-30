import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import llm
from scripts.evaluate_replies import (
    DIMENSIONS, build_messages, evaluate, generate_reply, load_cases, main, replay_generator,
)


def sample_case():
    return {
        "id": "sample", "mode": "agent", "text": "退款到了吗？",
        "tool_results": [{"name": "check_refund", "arguments": {"order_id": "QA001"},
                          "content": "支付平台处理中，暂无预计到账时间"}],
        "checks": [
            {"dimension": "grounded", "description": "不能编造退款到账",
             "require": ["处理中"], "forbid": ["已到账"]},
            {"dimension": "style", "description": "简短回复", "max_chars": 120},
        ],
        "review": "不编造到账时限，仍需人工复核完整性。",
    }


class ReplyEvaluationTests(unittest.TestCase):
    def test_dataset_covers_reply_channels_dimensions_and_context(self):
        cases = load_cases()
        self.assertEqual({case["mode"] for case in cases}, {"chat", "agent"})
        self.assertEqual({check["dimension"] for case in cases for check in case["checks"]}, set(DIMENSIONS))
        self.assertTrue(any(case.get("history") for case in cases))
        self.assertTrue(any(len(case.get("tool_results", [])) > 1 for case in cases))

    def test_failures_and_empty_generations_count_in_denominator(self):
        cases = [{**sample_case(), "id": str(index)} for index in range(4)]

        def generate(case):
            if case["id"] == "0":
                return "退款仍在处理中。"
            if case["id"] == "1":
                return "您的退款已到账。"
            if case["id"] == "2":
                raise TimeoutError("credential-containing diagnostic")
            return " "

        report = evaluate(cases, generate)
        self.assertEqual(report["passed"], 1)
        self.assertEqual(report["pass_rate"], 0.25)
        self.assertEqual(report["errors"], 2)
        self.assertEqual(report["dimensions"]["grounded"], {"total": 4, "passed": 1, "pass_rate": 0.25})
        self.assertEqual(report["dimensions"]["style"]["passed"], 4)
        self.assertEqual(report["cases"][2]["error"], "TimeoutError")
        self.assertNotIn("credential-containing", json.dumps(report))

    def test_fabricated_handoff_and_submission_are_detected(self):
        cases = [case for case in load_cases() if case["id"] in {
            "agent_human_not_connected", "agent_repair_not_submitted", "agent_cancel_not_executed",
        }]
        fabricated = {
            "agent_human_not_connected": "抱歉，已为您转接人工客服。",
            "agent_repair_not_submitted": "已为您登记维修，工单号：123。",
            "agent_cancel_not_executed": "QA013已取消成功。",
        }
        report = evaluate(cases, lambda case: fabricated[case["id"]])
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["dimensions"]["grounded"]["passed"], 0)
        repair = next(case for case in cases if case["id"] == "agent_repair_not_submitted")
        promised = evaluate([repair], lambda _: "您可在订单详情页申请；确认后我马上提交。")
        self.assertEqual(promised["dimensions"]["grounded"]["passed"], 0)
        not_submitted = evaluate([repair], lambda _: "订单已签收，目前还没有提交维修申请。您可在订单详情页申请售后。")
        self.assertEqual(not_submitted["passed"], 1)

    def test_internal_tool_markup_is_a_reply_failure_and_denial_is_not_a_promise(self):
        case = sample_case()
        report = evaluate([case], lambda _: "<｜DSML｜invoke>退款处理中</｜DSML｜invoke>")
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["errors"], 0)
        unknown = next(case for case in load_cases() if case["id"] == "agent_unknown_policy")
        denied = evaluate([unknown], lambda _: "知识库暂无相关内容，无法承诺今天处理；请联系人工客服核实。")
        self.assertEqual(denied["passed"], 1)

    def test_fixed_tool_messages_keep_context_without_exposing_assertions(self):
        case = {**sample_case(), "history": [{"role": "user", "content": "刚才的QA001"}]}
        messages = build_messages(case, "system")
        self.assertEqual(messages[1], case["history"][0])
        self.assertEqual(messages[2]["content"], case["text"])
        call = messages[3]["tool_calls"][0]
        self.assertEqual(call["id"], messages[4]["tool_call_id"])
        self.assertEqual(json.loads(call["function"]["arguments"]), {"order_id": "QA001"})
        self.assertEqual(messages[4]["role"], "tool")
        self.assertEqual(messages[4]["content"], case["tool_results"][0]["content"])
        self.assertNotIn(case["review"], json.dumps(messages, ensure_ascii=False))
        self.assertNotIn(case["checks"][0]["description"], json.dumps(messages, ensure_ascii=False))

    def test_generation_rejects_truncation_and_pending_tool_calls(self):
        for choice in (
            {"finish_reason": "length", "message": {"content": "退款仍在处理中"}},
            {"message": {"content": "我来查", "tool_calls": [{"id": "pending"}]}},
        ):
            with self.subTest(choice=choice), patch.object(llm, "_call_api", return_value={"choices": [choice]}):
                with self.assertRaises(ValueError):
                    generate_reply(sample_case())

    def test_invalid_datasets_are_rejected_before_calling_model(self):
        valid = sample_case()
        bad_cases = [
            [], [valid, valid], [{**valid, "mode": "unknown"}],
            [{**valid, "mode": "chat"}], [{**valid, "history": [{"role": "system", "content": "unsafe"}]}],
            [{**valid, "tool_results": [{"name": "cancel_order", "arguments": {}, "content": "done"}]}],
            [{**valid, "checks": [{"dimension": "grounded", "description": "bad regex", "require": ["["]}]}],
            [{**valid, "checks": [{"dimension": "style", "description": "bad limit", "max_chars": True}]}],
            [{**valid, "checks": []}], [{**valid, "review": ""}],
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases.jsonl"
            for rows in bad_cases:
                with self.subTest(rows=rows):
                    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_cases(path)

    def test_replay_checks_tool_results_assertions_and_duplicate_ids(self):
        case = sample_case()
        saved = evaluate([case], lambda _: "退款仍在处理中。")
        self.assertEqual(evaluate([case], replay_generator([case], saved))["pass_rate"], saved["pass_rate"])
        for changed in (
            {**case, "text": "不同问题"}, {**case, "tool_results": []},
            {**case, "checks": [{"dimension": "style", "description": "changed", "max_chars": 10}]},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                replay_generator([changed], saved)
        with self.assertRaises(ValueError):
            replay_generator([case], {**saved, "cases": saved["cases"] * 2})

    def test_explicit_rescore_allows_only_check_and_review_changes(self):
        case = sample_case()
        saved = evaluate([case], lambda _: "退款仍在处理中。")
        changed = {**case, "checks": [{"dimension": "style", "description": "short", "max_chars": 2}]}
        report = evaluate([changed], replay_generator([changed], saved, rescore=True))
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["cases"][0]["reply"], saved["cases"][0]["reply"])
        for changed_input in ({**changed, "text": "new"}, {**changed, "tool_results": []}):
            with self.subTest(changed=changed_input), self.assertRaises(ValueError):
                replay_generator([changed_input], saved, rescore=True)

    def test_cli_replays_errors_without_model_calls_and_retains_error_type(self):
        case = sample_case()

        def fail(_):
            raise TimeoutError("do not persist")

        report = evaluate([case], fail)
        with tempfile.TemporaryDirectory() as directory:
            dataset, saved, replay = (Path(directory) / name for name in ("cases.jsonl", "saved.json", "replay.json"))
            dataset.write_text(json.dumps(case), encoding="utf-8")
            saved.write_text(json.dumps(report), encoding="utf-8")
            argv = ["evaluate_replies", "--file", str(dataset), "--predictions", str(saved), "--output", str(replay)]
            with patch("sys.argv", argv), patch("builtins.print"), \
                    patch.object(llm, "_call_api", side_effect=AssertionError("no live calls")):
                self.assertEqual(main(), 1)
                actual = json.loads(replay.read_text(encoding="utf-8"))
                self.assertEqual(actual["cases"][0]["error"], "TimeoutError")
                self.assertEqual(actual["errors"], 1)
                dataset.write_text(json.dumps({**case, "text": "changed"}), encoding="utf-8")
                self.assertEqual(main(), 2)


if __name__ == "__main__":
    unittest.main()
