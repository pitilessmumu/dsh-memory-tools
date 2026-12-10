# coding: utf-8
"""暂存箱只读路径回归：#、百分号、空格及中文不能被当成URI结构。"""
from pathlib import Path
import sqlite3
import tempfile
import unittest

from 共用.册 import 暂存箱

class ReadOnlyPathTests(unittest.TestCase):
    def test_special_characters_and_read_only(self):
        with tempfile.TemporaryDirectory(prefix="暂存#百分% 空格-") as directory:
            path = Path(directory) / "测试 库#1%.db"
            con = sqlite3.connect(str(path))
            con.execute("CREATE TABLE check_table(value)")
            con.execute("INSERT INTO check_table VALUES (1)")
            con.commit()
            con.close()
            old = 暂存箱.箱子路
            暂存箱.箱子路 = lambda: path
            try:
                con = 暂存箱._开读()
                try:
                    self.assertEqual(con.execute("SELECT value FROM check_table").fetchone()[0], 1)
                    with self.assertRaises(sqlite3.OperationalError):
                        con.execute("INSERT INTO check_table VALUES (2)")
                finally:
                    con.close()
            finally:
                暂存箱.箱子路 = old

    def test_missing_file_is_not_created(self):
        with tempfile.TemporaryDirectory(prefix="暂存#缺失-") as directory:
            path = Path(directory) / "不存在.db"
            old = 暂存箱.箱子路
            暂存箱.箱子路 = lambda: path
            try:
                self.assertIsNone(暂存箱._开读())
                self.assertFalse(path.exists())
            finally:
                暂存箱.箱子路 = old

if __name__ == "__main__":
    unittest.main(verbosity=2)
