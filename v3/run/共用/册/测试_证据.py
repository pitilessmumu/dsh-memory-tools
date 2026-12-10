# coding: utf-8
"""证据出口回归：只用替身检索，不读写真库、不加载模型。"""
import ast
import copy
import json
from pathlib import Path
import types
import unittest

from 共用.册 import 回话

RUN = Path(__file__).resolve().parents[2]

def extracted(path, names, env):
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(nodes) == len(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), env)
    return env

def raw():
    return {"anchor": "aaaaaaaa-001", "sid": "aaaaaaaa", "kind": "木木", "text": "那天在商场吃面"}

def summary():
    return dict(raw(), anchor="ac000001-001", sid="ac000001", kind="规矩", score=0.99, page_key="有坐标")

class EvidenceTests(unittest.TestCase):
    def test_raw_is_not_verified(self):
        got = 回话.证据({"segs": [raw()]})
        self.assertEqual(got["级"], "原文段")
        self.assertIn("没逐字复核", got["因"])

    def test_real_session_id_starting_ac_is_not_a_standard_memory(self):
        self.assertEqual(回话.证据({"segs": [dict(raw(), sid="ac12ab34")]})["级"], "原文段")

    def test_summary_does_not_become_raw_with_score_and_key(self):
        self.assertEqual(回话.证据({"segs": [summary()]})["级"], "线索")

    def test_mixed_material_is_a_clue(self):
        self.assertEqual(回话.证据({"segs": [raw(), summary()]})["级"], "线索")

    def test_unknown_source_is_a_clue(self):
        self.assertEqual(回话.证据({"segs": [{"text": "提到了这件事"}]})["级"], "线索")

    def test_staged_missing_coordinates_visible(self):
        got = 回话.证据({"segs": [dict(raw(), staged=True)]})
        self.assertEqual(got["级"], "线索")
        self.assertIn("没有页坐标", got["因"])

    def test_stale_index(self):
        got = 回话.证据({"segs": [raw()], "跳过": [{"步": "索引新鲜度", "错": "索引过期了，本次只报不建"}]})
        self.assertEqual(got["级"], "线索")

    def test_retrieval_error(self):
        self.assertEqual(回话.证据({"err": "库没读到", "segs": []})["级"], "不足")

    def test_rerank_failure(self):
        self.assertEqual(回话.证据({"segs": [raw()], "rerank_err": "模型没找到"})["级"], "降级")

    def test_failure_diagnostic_with_hits(self):
        self.assertEqual(回话.证据({"segs": [raw()], "跳过": [{"步": "抽屉", "错": "问智谱失败（URLError）"}]})["级"], "降级")

    def test_recovered_diagnostic_not_a_failure(self):
        self.assertEqual(回话.证据({"segs": [raw()], "跳过": [{"步": "推翻登记表", "错": "旧锚失效，用指纹认回5条"}]})["级"], "原文段")

    def test_no_hit_note_does_not_invent_a_clue(self):
        self.assertEqual(回话.证据({"segs": [], "note": "没找到这件事"})["级"], "不足")

    def test_timeline_is_a_clue(self):
        self.assertEqual(回话.证据({"segs": [], "lines": ["九点出门"]})["级"], "线索")

    def test_does_not_mutate_candidates(self):
        data = {"segs": [raw(), summary()], "note": "保留全部候选", "route": "重排"}
        before = copy.deepcopy(data)
        回话.证据(data)
        self.assertEqual(data, before)

    def test_search_wrapper_attaches_evidence(self):
        # 2026-11-30 09:12 改成真 import + 只换 _search_impl：原来是把 "回话" 直接塞进替身
        # 环境，顺手把生产里缺的模块级 import 遮掉了——当天就是这么漏出一次 NameError 的。
        from 共用.册 import 找相关 as 真找相关
        _impl, _阈 = 真找相关._search_impl, 真找相关.检查阈值
        真找相关._search_impl = lambda *a, **kw: {"segs": [summary()]}
        真找相关.检查阈值 = lambda: None
        try:
            result = 真找相关.search("上次说的那件事")
        finally:
            真找相关._search_impl, 真找相关.检查阈值 = _impl, _阈
        self.assertEqual(result["证据"]["级"], "线索")
        self.assertEqual(len(result["segs"]), 1)

    def test_majority_raw_is_still_raw(self):
        # 一段摘要混在三段原文里，不该把整批压成线索（一票否决会让「原文段」这级出不来）。
        got = 回话.证据({"segs": [raw(), dict(raw(), anchor="aaaaaaaa-002"), summary()]})
        self.assertEqual(got["级"], "原文段")
        self.assertIn("2/3", got["因"])

    def test_facts_stay_raw(self):
        # 事实 仍在原文种里（2026-11-30 早上注入那支用例已定：事实段算原文命中）。
        self.assertEqual(回话.证据({"segs": [dict(raw(), kind="事实")]})["级"], "原文段")

    def test_staged_bin_unreadable_via_warn_is_degraded(self):
        # 2026-12-03 全审第 5 条：同一条「暂存箱读不动」，走 warn 原来直接被当成原文段。
        got = 回话.证据({"segs": [raw()],
                        "warn": ["暂存箱没读到（OSError: 箱坏了）"]})
        self.assertEqual(got["级"], "降级")
        self.assertIn("暂存箱没读到", got["因"])

    def test_staged_bin_unreadable_via_skip_uses_same_label(self):
        got = 回话.证据({"segs": [raw()],
                        "跳过": [{"步": "暂存箱", "错": "暂存箱读不动（OSError: 箱坏了）"}]})
        self.assertEqual(got["级"], "降级")
        self.assertIn("暂存箱没读到", got["因"])

    def main_env(self, responses, supplementary=None):
        pending = iter(responses)
        def invoke(name, *a, **kw):
            return supplementary if name == "重审" else copy.deepcopy(next(pending))
        env = {"共用": types.SimpleNamespace(调=invoke), "json": json,
               "_嚼一次": lambda q: ({}, {}), "_响铃": lambda: None,
               "_没定向的话": lambda d: "", "_摘当前原话": lambda: ""}
        return extracted(RUN / "main/main.py", {"子_找相关"}, env)

    def test_human_output_also_has_grade(self):
        env = self.main_env([{"segs": [summary()], "route": "重排"}])
        text = env["子_找相关"](["上次的事", "--不保真"])
        self.assertIn("【证据：线索】", text)

    def test_fidelity_fallback_json_uses_actual_segments(self):
        env = self.main_env([{"segs": [], "err": "子问没查成"},
                             {"segs": [raw()], "route": "重排", "跳过": []}])
        result = json.loads(env["子_找相关"](["整理后的问题", "--原话", "我上次聊的那碗面", "--json"]))
        self.assertEqual(result["route"], "保真口")
        self.assertEqual(result["segs"], [raw()])
        self.assertEqual(result["证据"]["级"], "原文段")
        self.assertIsNone(result.get("err"))

    def test_supplementary_json_matches_adopted_segments(self):
        env = self.main_env([{"segs": [], "route": "安静", "err": "旧路失败"}], supplementary={
            "结果": {"segs": [summary()], "route": "抽屉", "note": "按补充定位"}})
        result = json.loads(env["子_找相关"](["上次的事", "--补", "商场", "--json", "--不保真"]))
        self.assertIsNone(result.get("err"))
        self.assertEqual(result["segs"], [summary()])
        self.assertEqual(result["证据"]["级"], "线索")

    def test_injection_consumes_same_grade(self):
        env = extracted(RUN / "模块/注入/__init__.py", {"_证据"}, {"回话": 回话})
        result = {"segs": [summary()]}
        self.assertEqual(env["_证据"](result, {}), ("线索", 回话.证据(result)["因"]))

    def test_drawer_summary_is_marked_and_says_not_verified(self):
        # 2026-11-30（第 17 条）：抽屉格那一路给的是条目正文＝现行状态摘要，不是原话。
        # 它 sid 常是 ac 开头（本来会被当归纳件抹掉），所以先认 `来源` 这个键。
        r = 回话.证据({"segs": [{"text": "条目正文", "sid": "ac000005",
                                 "kind": "记忆", "来源": "摘要"}]})
        self.assertEqual(r["级"], "线索")
        self.assertIn("没回原文核", r["因"])

    def test_mixed_summary_and_original_keeps_grade_but_says_there_is_summary(self):
        段 = [{"text": "原话一", "sid": "3954db17", "kind": "木木"},
              {"text": "原话二", "sid": "3954db17", "kind": "二夏"},
              {"text": "条目正文", "sid": "ac000005", "kind": "记忆", "来源": "摘要"}]
        r = 回话.证据({"segs": 段})
        self.assertEqual(r["级"], "原文段")
        self.assertIn("抽屉摘要", r["因"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
