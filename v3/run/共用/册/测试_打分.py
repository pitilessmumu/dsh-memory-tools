# coding: utf-8
"""打分回归（2026-12-03 全审第 45 轮点名）：_load 失败不许把半成品缓存住。

旧版先把 _sess 赋进全局、再加载分词器；分词器一失败，第二次调用只看 _sess 不是 None
就直接回 (sess, None)——坏掉的 session 被当成加载好了，后面所有人拿着没有分词器的
session 去 encode。这里用假的 onnxruntime / tokenizers 让分词器第一次失败、第二次
成功，钉住「失败什么都不留、下一次真重试、三样齐了才落全局」。

不加载真模型、不读写库。跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_打分.py
"""
import os
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

这里 = __file__
run根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(这里))))
sys.path.insert(0, run根)

from 共用.册 import 打分  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


class _假分词器:
    def from_file(self, 路):
        return self

    def enable_truncation(self, **kw):
        pass

    def enable_padding(self, **kw):
        pass

    def token_to_id(self, 字):
        return 1 if 字 == "<pad>" else None

    def id_to_token(self, i):
        return "<pad>"


class _坏分词器:
    def from_file(self, 路):
        raise RuntimeError("分词器坏了")


class _假选项:
    def __init__(self):
        self.intra_op_num_threads = 0


def _假ort():
    return types.SimpleNamespace(SessionOptions=_假选项,
                                 InferenceSession=lambda *a, **kw: object())


def _造模型目录(d):
    p = Path(d)
    (p / "model_int8.onnx").write_bytes(b"x")
    (p / "tokenizer.json").write_text("{}", encoding="utf-8")
    return p


原 = (打分._sess, 打分._tok, 打分._pad_id)
try:
    with tempfile.TemporaryDirectory() as d:
        m = _造模型目录(d)
        with patch.dict(sys.modules, {"onnxruntime": _假ort(),
                                      "tokenizers": types.SimpleNamespace(Tokenizer=_坏分词器())}), \
                patch.object(打分, "模型目录", return_value=m):
            打分._sess = 打分._tok = None
            try:
                打分._load()
            except RuntimeError:
                pass
        核("打分-分词器失败后 _sess 不许留半成品", 打分._sess, None)
        核("打分-分词器失败后 _tok 也是空", 打分._tok, None)

        with patch.dict(sys.modules, {"onnxruntime": _假ort(),
                                      "tokenizers": types.SimpleNamespace(Tokenizer=_假分词器())}), \
                patch.object(打分, "模型目录", return_value=m):
            sess, tok = 打分._load()
        核("打分-失败后第二次真重试（不直接回 sess,None）", tok is not None, True)
        核("打分-重试成功才把三样一起落全局", (打分._sess is sess, 打分._tok is tok), (True, True))
finally:
    打分._sess, 打分._tok, 打分._pad_id = 原

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
