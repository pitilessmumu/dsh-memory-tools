# coding: utf-8
"""索引新鲜度回归（2026-12-01 外审两条）。

一、DB_INDEX 指到别的库时，新鲜度必须跟着当前库走：默认库仍读 路径.索引戳()
   （老路一个字节不变）；别的库只看它自己的 mtime，绝不读默认库那份戳。
二、索引状态是「这一次查询」的共同上下文：补搜／保真那一路接管时仍带着首轮那句
   「索引过期」；但状态只记查询开始那一刻，之后库被重建了也不改口。

只造临时文件，不碰生产库、不碰记忆柜。
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from 共用.册 import 路径, 索引新旧, 找相关


def _写戳(路, 秒, 欠账=""):
    """按 索引新旧 读的格式写一份戳：时间 / 切词口径 / 欠账。"""
    路.parent.mkdir(parents=True, exist_ok=True)
    路.write_text("%.0f\n%s\n%s\n" % (秒, 索引新旧._now_vocab(), 欠账), encoding="utf-8")


def _造库(路, 秒):
    """造一个占位库文件，把 mtime 定死（新鲜度只看 stat，不读内容）。"""
    路.parent.mkdir(parents=True, exist_ok=True)
    路.write_bytes(b"SQLite format 3\x00")
    os.utime(str(路), (秒, 秒))


class _无DB索引(unittest.TestCase):
    """默认库那组：确保 DB_INDEX 不在，测完把原值放回去。"""

    def setUp(self):
        self._旧 = os.environ.pop("DB_INDEX", None)

    def tearDown(self):
        os.environ.pop("DB_INDEX", None)
        if self._旧 is not None:
            os.environ["DB_INDEX"] = self._旧


class 默认库新鲜度Tests(_无DB索引):
    def test_默认库仍按戳判新(self):
        with tempfile.TemporaryDirectory() as d:
            戳 = Path(d) / ".index-stamp"
            _写戳(戳, 2000)
            with patch.object(索引新旧, "_newest", return_value=1000.0), \
                    patch.object(路径, "索引戳", return_value=戳):
                旧, _, 秒 = 索引新旧.stale()
        self.assertFalse(旧)
        self.assertEqual(秒, 2000.0)

    def test_默认库仍按戳判旧(self):
        with tempfile.TemporaryDirectory() as d:
            戳 = Path(d) / ".index-stamp"
            _写戳(戳, 500)
            with patch.object(索引新旧, "_newest", return_value=1000.0), \
                    patch.object(路径, "索引戳", return_value=戳):
                旧, _, 秒 = 索引新旧.stale()
        self.assertTrue(旧)
        self.assertEqual(秒, 500.0)
        self.assertIn("比索引", 索引新旧.LAST_WHY)

    def test_默认库文件不在要报库不在(self):
        """2026-12-03 全审第 6 条：戳再新，默认库文件没了也得报过期。"""
        with tempfile.TemporaryDirectory() as d:
            戳 = Path(d) / ".index-stamp"
            _写戳(戳, 2000)
            库 = Path(d) / "默认库.db"          # 故意不建
            with patch.object(索引新旧, "_newest", return_value=1000.0), \
                    patch.object(路径, "索引戳", return_value=戳), \
                    patch.object(路径, "库当前", return_value=库), \
                    patch.object(路径, "是默认库", return_value=True):
                旧, _, 秒 = 索引新旧.stale()
        self.assertTrue(旧)
        self.assertEqual(秒, 0.0)
        self.assertIn("库不在", 索引新旧.LAST_WHY)


class 自定义库新鲜度Tests(unittest.TestCase):
    def setUp(self):
        self._旧 = os.environ.get("DB_INDEX")

    def tearDown(self):
        os.environ.pop("DB_INDEX", None)
        if self._旧 is not None:
            os.environ["DB_INDEX"] = self._旧

    def test_自定义库不读默认戳(self):
        """默认戳说「旧」、库自己说「新」时，必须信库自己的 mtime。"""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            库 = d / "别的库.db"
            _造库(库, 3000)
            os.environ["DB_INDEX"] = str(库)
            # 默认戳写 500（若被读到就会判旧）；直接让它被读到就报错，钉死「不读」。
            with patch.object(索引新旧, "_newest", return_value=1000.0), \
                    patch.object(路径, "索引戳",
                                 side_effect=AssertionError("自定义库不许读默认戳")):
                旧, _, 秒 = 索引新旧.stale()
        self.assertFalse(旧)
        self.assertEqual(秒, 3000.0)

    def test_自定义库按自己的mtime判旧(self):
        with tempfile.TemporaryDirectory() as d:
            库 = Path(d) / "别的库.db"
            _造库(库, 500)
            os.environ["DB_INDEX"] = str(库)
            with patch.object(索引新旧, "_newest", return_value=1000.0):
                旧, _, 秒 = 索引新旧.stale()
        self.assertTrue(旧)
        self.assertEqual(秒, 500.0)
        self.assertIn("索引库", 索引新旧.LAST_WHY)

    def test_自定义库不在算过期(self):
        with tempfile.TemporaryDirectory() as d:
            库 = Path(d) / "还没建.db"
            os.environ["DB_INDEX"] = str(库)
            with patch.object(索引新旧, "_newest", return_value=1000.0):
                旧, _, 秒 = 索引新旧.stale()
        self.assertTrue(旧)
        self.assertEqual(秒, 0.0)
        self.assertIn("不在", 索引新旧.LAST_WHY)

    def test_是默认库认得出同一份库(self):
        os.environ.pop("DB_INDEX", None)
        self.assertTrue(路径.是默认库())
        with tempfile.TemporaryDirectory() as d:
            os.environ["DB_INDEX"] = str(Path(d) / "别的.db")
            self.assertFalse(路径.是默认库())


class 跨接管路诊断Tests(unittest.TestCase):
    """第二路（补搜／保真）接管时，首轮那句诊断要原样带上，且只判一次、不改口。"""

    def setUp(self):
        找相关._重置新鲜度上下文()
        self._旧 = {k: os.environ.pop(k, None)
                    for k in ("DSH_NO_AUTOREBUILD", "DSH_NO_AUTO_REBUILD", "DSH_ALLOW_REBUILD")}
        索引新旧.LAST_WHY = "戳比文件旧"

    def tearDown(self):
        找相关._重置新鲜度上下文()
        for k, v in self._旧.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def _过期的话(self, 跳过):
        return [x["错"] for x in 跳过 if x.get("步") == "索引新鲜度" and "索引过期" in x.get("错", "")]

    def test_第二路仍带索引过期说明(self):
        with patch.object(索引新旧, "stale", return_value=(True, 9999.0, 1.0)) as 判:
            第一路 = []
            找相关._check_index_fresh(跳过=第一路)
            第二路 = []
            找相关._check_index_fresh(跳过=第二路)
        判.assert_called_once()                 # 只真判一次
        self.assertEqual(len(self._过期的话(第一路)), 1)
        self.assertEqual(len(self._过期的话(第二路)), 1)
        self.assertEqual(第二路, 第一路)          # 两路带的是同一份诊断

    def test_后续重建不改口(self):
        with patch.object(索引新旧, "stale", return_value=(True, 9999.0, 1.0)):
            第一路 = []
            找相关._check_index_fresh(跳过=第一路)
        # 模拟这一趟跑的过程中库被重建好了：第二路不许因此改口成「索引是新的」
        with patch.object(索引新旧, "stale", return_value=(False, 0.0, 9999.0)) as 再判:
            第二路 = []
            找相关._check_index_fresh(跳过=第二路)
        再判.assert_not_called()
        self.assertEqual(len(self._过期的话(第二路)), 1)

    def test_查询开始时是新的就一路都不报(self):
        with patch.object(索引新旧, "stale", return_value=(False, 0.0, 9999.0)) as 判:
            第一路, 第二路 = [], []
            找相关._check_index_fresh(跳过=第一路)
            找相关._check_index_fresh(跳过=第二路)
        判.assert_called_once()
        self.assertEqual(第一路, [])
        self.assertEqual(第二路, [])


class 写账结果Tests(unittest.TestCase):
    """2026-12-03 全审第 7 条：写账／写日志失败，记成、_记结果 不许照样回 True。"""

    def _临时路(self, d):
        return Path(d) / "自动重建.json", Path(d) / "自动重建.log"

    def test_记成_写账失败不返回True(self):
        with tempfile.TemporaryDirectory() as d:
            账, 日志 = self._临时路(d)
            with patch.object(路径, "自动重建账", return_value=账), \
                    patch.object(路径, "自动重建日志", return_value=日志), \
                    patch.object(索引新旧, "_写账", return_value=False):
                self.assertFalse(索引新旧.记成("测"))

    def test_记成_写日志失败不返回True(self):
        with tempfile.TemporaryDirectory() as d:
            账, 日志 = self._临时路(d)
            with patch.object(路径, "自动重建账", return_value=账), \
                    patch.object(路径, "自动重建日志", return_value=日志), \
                    patch.object(索引新旧, "_写日志", return_value=False):
                self.assertFalse(索引新旧.记成("测"))

    def test_记结果_写账失败不返回True(self):
        with tempfile.TemporaryDirectory() as d:
            账, 日志 = self._临时路(d)
            with patch.object(路径, "自动重建账", return_value=账), \
                    patch.object(路径, "自动重建日志", return_value=日志), \
                    patch.object(索引新旧, "_写账", return_value=False):
                self.assertFalse(索引新旧._记结果(True, 0, "测"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
