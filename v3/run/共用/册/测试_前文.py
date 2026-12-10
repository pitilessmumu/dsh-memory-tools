# coding: utf-8
"""继承锚：临时压缩日志、替身检索及真正命令参数解析；不动真日志和真库。"""
import copy
import datetime
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import zstandard
from 共用.册 import 前文, 找相关, 时间词

RUN = Path(__file__).resolve().parents[2]
TZ = datetime.timezone(datetime.timedelta(hours=8))
NOW = datetime.datetime(2026, 11, 30, 20, 0, tzinfo=TZ)
SID = "aaaaaaaa-1111-2222-3333-444444444444"
ANCHOR = {"日": "2026-11-28", "原话": "11月28日换过壳", "拍": "10:00", "壳": SID}

def message(text, when=NOW, kind="user", event="user/message"):
    return {"type": event, "time": when.timestamp() * 1000,
            "data": {"source": {"kind": kind}, "content": text}}

class LogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="前文-测-")
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def log(self, rows, sid=SID, origin="user", single=False):
        p = self.root / ("session-" + sid) / "session.v4.jsonl.zstd"
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps({"type": "session", "origin": origin}) + "\n"]
        lines += [json.dumps(row, ensure_ascii=False) + "\n" for row in rows]
        compressor = zstandard.ZstdCompressor()
        p.write_bytes(compressor.compress("".join(lines).encode()) if single else
                      b"".join(compressor.compress(line.encode()) for line in lines))
        return p

    def get(self, sid=SID, **kwargs):
        return 前文.最近时间(sid, 会话目录=self.root, 现在=NOW, **kwargs)

    def test_relative_date_uses_message_day(self):
        self.log([message("昨天换壳", NOW - datetime.timedelta(days=1))])
        self.assertEqual(self.get()["日"], "2026-11-28")

    def test_latest_human_date_and_original_text(self):
        self.log([message("11月27日聊过"), message("11月28日换壳", kind="dictation")])
        got = self.get()
        self.assertEqual((got["日"], got["原话"], got["拍"]), ("2026-11-28", "11月28日换壳", "20:00"))

    def test_program_and_assistant_are_not_user(self):
        self.log([message("11月27日换过"), message("[程序] 今天更新"),
                  message("今天修好了", event="assistant/message")])
        self.assertEqual(self.get()["日"], "2026-11-27")

    def test_other_session_is_not_selected(self):
        self.log([message("11月27日换过")])
        self.log([message("今天换过")], sid="bbbbbbbb-1111-2222-3333-444444444444")
        self.assertEqual(self.get()["日"], "2026-11-27")

    def test_no_session_does_not_pick_latest(self):
        self.log([message("今天换过")])
        with patch.dict(os.environ, {"DSH_SESSION_ID": "", "ERXIA_SESSION": ""}):
            self.assertIsNone(self.get(sid=None))

    def test_ambiguous_session_prefix(self):
        self.log([message("昨天换过")])
        self.log([message("今天换过")], sid="aaaaaaaa-2222-2222-3333-444444444444")
        self.assertIsNone(self.get(sid="aaaaaaaa"))

    def test_subagent_rejected(self):
        self.log([message("今天换过")], origin="subagent")
        self.assertIsNone(self.get())

    def test_old_message_outside_window(self):
        self.log([message("昨天换过", NOW - datetime.timedelta(days=3))])
        self.assertIsNone(self.get())

    def test_no_date_is_none(self):
        self.log([message("那次怎么弄的")])
        self.assertIsNone(self.get())

    def test_multi_date_does_not_reuse_older_anchor(self):
        self.log([message("11月26日换过"), message("11月27日和11月28日都聊过")])
        self.assertIsNone(self.get())

    def test_week_is_not_collapsed_to_a_day(self):
        self.log([message("上周讨论过")])
        self.assertIsNone(self.get())

    def test_single_frame(self):
        self.log([message("11月28日换过")], single=True)
        self.assertEqual(self.get()["日"], "2026-11-28")

    def test_broken_log_returns_none_with_reason(self):
        p = self.log([])
        p.write_bytes(b"not zstandard")
        warnings = []
        self.assertIsNone(self.get(告警=warnings))
        self.assertTrue(warnings)

    def test_bounded_tail_can_start_after_large_old_frame(self):
        self.log([message("11月27日换过"), message("X" * 20000, event="assistant/message"),
                  message("11月28日换过")])
        with patch.object(前文, "_压缩上限", 180):
            self.assertEqual(self.get()["日"], "2026-11-28")

    def test_invalid_day_window_rejected(self):
        with self.assertRaises(ValueError):
            self.get(几天=0)

    def test_parser_reference_date_cross_year(self):
        self.assertEqual(时间词.parse_time("昨天", 今天=datetime.date(2026, 1, 1))[1], ["2025-12-31"])

class SearchTests(unittest.TestCase):
    def run_search(self, query, anchor=None):
        calls = []
        def fake(q, **kwargs):
            calls.append((q, kwargs))
            return {"q": q, "route": "重排", "segs": [{"text": "线索", "kind": "木木", "score": .5}]}
        with patch.object(找相关, "_search_impl", side_effect=fake):
            result = 找相关.search(query, 前文=anchor)
        return calls, result

    def test_anchor_with_pronoun_uses_existing_date_route(self):
        calls, result = self.run_search("那次换壳怎么弄的", ANCHOR)
        self.assertEqual(calls[0][0], "2026-11-28 那次换壳怎么弄的")
        self.assertEqual(calls[0][1]["原问"], "那次换壳怎么弄的")
        self.assertIsNone(calls[0][1]["嚼过"])
        self.assertEqual(result["q"], "那次换壳怎么弄的")
        self.assertEqual(result["继承锚"]["日"], "2026-11-28")
        self.assertIn("未确认", result["note"])

    def test_current_explicit_date_wins(self):
        calls, result = self.run_search("昨天那次换壳", ANCHOR)
        self.assertEqual(calls[0][0], "昨天那次换壳")
        self.assertNotIn("原问", calls[0][1])
        self.assertNotIn("继承锚", result)

    def test_none_anchor_keeps_original_result(self):
        _, old = self.run_search("那次换壳")
        _, missing = self.run_search("那次换壳", {})
        self.assertEqual(old, missing)

    def test_no_pronoun_means_no_time_added(self):
        calls, result = self.run_search("换壳怎么办", ANCHOR)
        self.assertEqual(calls[0][0], "换壳怎么办")
        self.assertNotIn("继承锚", result)

    def test_last_time_is_unresolved_pronoun(self):
        calls, _ = self.run_search("上次换壳怎么弄", ANCHOR)
        self.assertTrue(calls[0][0].startswith("2026-11-28 "))

    def test_hour_and_future_are_not_overridden(self):
        for text in ["那次下午三点的事", "明天那次开会"]:
            calls, result = self.run_search(text, ANCHOR)
            self.assertEqual(calls[0][0], text)
            self.assertNotIn("继承锚", result)

    def test_invalid_anchor_does_not_change_search(self):
        calls, _ = self.run_search("那次换壳", dict(ANCHOR, 日="2026-99-99"))
        self.assertEqual(calls[0][0], "那次换壳")

    def test_does_not_mutate_anchor(self):
        anchor = copy.deepcopy(ANCHOR)
        self.run_search("那次换壳", anchor)
        self.assertEqual(anchor, ANCHOR)

    def test_memory_gate_still_sees_original_question(self):
        asked = []
        with patch.object(找相关, "_check_index_fresh"), patch.object(找相关.存储, "段数", return_value=1), \
                patch.object(找相关, "_是记忆问", side_effect=lambda q, **kw: asked.append(q) or False):
            result = 找相关.search("那次换壳", 前文=ANCHOR)
        self.assertEqual(asked, ["那次换壳"])
        self.assertEqual(result["route"], "不是记忆问题")

class CommandTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("前文测试主程序", RUN / "main/main.py")
        self.main = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.main)

    def call(self, args):
        calls = []
        def invoke(name, q, **kwargs):
            calls.append((q, kwargs))
            return {"q": q, "route": "重排", "segs": []}
        with patch.object(self.main, "_嚼一次", return_value=({}, {})), \
                patch.object(self.main, "_响铃", return_value=None), \
                patch.object(self.main.共用, "调", side_effect=invoke), \
                patch.object(前文, "最近时间", return_value=ANCHOR) as reader:
            result = json.loads(self.main.子_找相关(args + ["--json", "--不保真"]))
        return calls, result, reader

    def test_switch_off_does_not_read_log(self):
        calls, result, reader = self.call(["那次换壳怎么弄"])
        reader.assert_not_called()
        self.assertNotIn("前文", calls[0][1])
        self.assertNotIn("前文自动", result)

    def test_switch_on_forwards_same_session_anchor(self):
        calls, result, reader = self.call(["那次换壳怎么弄", "--前文自动", "--前文壳", SID])
        reader.assert_called_once_with(壳=SID, 告警=[])
        self.assertEqual(calls[0][1]["前文"], ANCHOR)
        self.assertEqual(calls[0][0], "那次换壳怎么弄")
        self.assertTrue(result["前文自动"]["取到"])

    def test_missing_session_argument_rejected(self):
        with self.assertRaises(ValueError):
            self.main.子_找相关(["那次换壳", "--前文自动", "--前文壳"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
