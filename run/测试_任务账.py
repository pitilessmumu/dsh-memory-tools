# coding: utf-8
"""任务账正门（`run\\任务账.py`）的常驻测试：列／加／销／改／核 五条路。

守的是任务账第 64 条：这个正门自己没测试，交接那一关全靠它退 3 不准就白搭，
而它又天天被调。测试只碰临时文件——`任务账.路` 指到 TemporaryDirectory 里，
生产那份 `state\\任务清单.json` 一个字节都不动。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 任务账


def _跑(argv):
    """跑一次正门，回 (退码, 打出来的字)。"""
    缓 = io.StringIO()
    with contextlib.redirect_stdout(缓):
        码 = 任务账.主(argv)
    return 码, 缓.getvalue()


class 任务账测试(unittest.TestCase):
    def setUp(self):
        self._旧路 = 任务账.路
        self._夹 = tempfile.TemporaryDirectory(prefix="任务账-")
        任务账.路 = os.path.join(self._夹.name, "任务清单.json")

    def tearDown(self):
        任务账.路 = self._旧路
        self._夹.cleanup()

    def _账(self):
        with io.open(任务账.路, encoding="utf-8") as f:
            return json.load(f)

    # ---- 加 ----

    def test_加一条并推更新于(self):
        码, 话 = _跑(["--加", "第一条活"])
        self.assertEqual(码, 0, 话)
        d = self._账()
        self.assertEqual([t["内容"] for t in d["条们"]], ["第一条活"])
        self.assertEqual(d["条们"][0]["状态"], "pending")
        self.assertTrue(d["更新于"].startswith(任务账.现在().strftime("%Y-%m-%d")),
                        "更新于没推到现在：%r" % d["更新于"])

    def test_加按内容去重(self):
        _跑(["--加", "同  一句话"])
        码, 话 = _跑(["--加", "同 一句话"])
        self.assertEqual(码, 0, 话)
        self.assertEqual(len(self._账()["条们"]), 1, "同一句话加了第二条")
        self.assertIn("已经有这一条", 话)

    def test_加空内容退二(self):
        码, 话 = _跑(["--加", "   "])
        self.assertEqual(码, 2, 话)
        self.assertFalse(os.path.exists(任务账.路), "参数错不该落地")

    def test_加状态只认三档(self):
        码, 话 = _跑(["--加", "某条", "--状态", "done"])
        self.assertEqual(码, 2, 话)

    # ---- 销 ----

    def test_销掉并写备注(self):
        _跑(["--加", "要销的"])
        码, 话 = _跑(["--销", "1", "--备注", "验过：退 0"])
        self.assertEqual(码, 0, 话)
        t = self._账()["条们"][0]
        self.assertEqual(t["状态"], "completed")
        self.assertEqual(t["备注"], "验过：退 0")

    def test_销没有的号退二(self):
        码, 话 = _跑(["--销", "9"])
        self.assertEqual(码, 2, 话)
        self.assertIn("没有第 9 条", 话)

    def test_销已完成的幂等(self):
        _跑(["--加", "already"])
        _跑(["--销", "1"])
        码, 话 = _跑(["--销", "1"])
        self.assertEqual(码, 0, 话)
        self.assertIn("本来就是 completed", 话)

    # ---- 改 ----

    def test_改状态与内容(self):
        _跑(["--加", "旧说法"])
        码, 话 = _跑(["--改", "1", "--状态", "in_progress", "--内容", "新说法"])
        self.assertEqual(码, 0, 话)
        t = self._账()["条们"][0]
        self.assertEqual(t["状态"], "in_progress")
        self.assertEqual(t["内容"], "新说法")

    def test_改非法状态退二(self):
        _跑(["--加", "某条"])
        码, 话 = _跑(["--改", "1", "--状态", "finished"])
        self.assertEqual(码, 2, 话)

    def test_改没有的号退二(self):
        码, 话 = _跑(["--改", "3", "--状态", "pending"])
        self.assertEqual(码, 2, 话)

    # ---- 核 ----

    def test_核今天退零(self):
        _跑(["--加", "今天的"])
        码, 话 = _跑(["--核"])
        self.assertEqual(码, 0, 话)
        self.assertIn("算过", 话)

    def test_核旧账退三(self):
        with io.open(任务账.路, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"更新于": "2026-01-01 09:00",
                       "条们": [{"内容": "陈的", "状态": "pending"}]}, f, ensure_ascii=False)
        码, 话 = _跑(["--核"])
        self.assertEqual(码, 3, 话)
        self.assertIn("没做完 1 条", 话)

    def test_核没有更新于也算旧的(self):
        with io.open(任务账.路, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"条们": []}, f, ensure_ascii=False)
        码, _ = _跑(["--核"])
        self.assertEqual(码, 3)

    # ---- 列 ----

    def test_列未完成只列没做完的(self):
        _跑(["--加", "做完了的"])
        _跑(["--加", "还没做的"])
        _跑(["--销", "1"])
        码, 话 = _跑(["--列", "--未完成"])
        self.assertEqual(码, 0, 话)
        self.assertIn("还没做的", 话)
        self.assertNotIn("做完了的", 话)
        self.assertIn("没做完 1 条", 话)

    # ---- 存 ----

    def test_写盘是整份JSON且不留临时文件(self):
        _跑(["--加", "某条"])
        with io.open(任务账.路, encoding="utf-8") as f:
            d = json.load(f)          # 能被完整解析：没写一半
        self.assertIn("条们", d)
        左 = [n for n in os.listdir(os.path.dirname(任务账.路)) if n.endswith(".tmp")]
        self.assertEqual(左, [], "写完还留着临时文件：%r" % 左)

    def test_读不动就退一(self):
        with io.open(任务账.路, "w", encoding="utf-8", newline="\n") as f:
            f.write("{ 这不是 json")
        码, 话 = _跑(["--列"])
        self.assertEqual(码, 1, 话)
        self.assertIn("读不动", 话)


if __name__ == "__main__":
    unittest.main(verbosity=2)
