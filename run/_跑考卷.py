# -*- coding: utf-8 -*-
"""直接调 量具.考卷（主入口会把「量具 考卷」当闲聊吞掉）。"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "v3", "run"))
from 模块 import 量具

sys.exit(量具.考卷([]))
