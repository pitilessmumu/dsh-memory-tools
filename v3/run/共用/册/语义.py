# coding: utf-8
# DECISION: 嵌入用 CLS 位池化，跟 bge 官方一致 | when: 2026-11-02 | cause: 现场逼的
"""语义：向量那一路（建坐标、算距离）。bge-small-zh-v1.5 onnx，CPU，不碰显存。

为什么要有这一路：字面对不上就得多来回一句。木木当时说「球」，改天说「圆」，
现算版按 1/2-gram 命中，一个词都对不上就整条落空；embed 压的就是这个误差。

册里的件三条：只 return 不 print、不 sys.exit、import 这一刻不干活；
路径只问 路径 册，子代理判据只认 归属 册，段落只问 切词 册。
建坐标要说的那句人话在 main（建语义）里说，这一册一个字都不往外喊。
"""
import hashlib
import os
import time
from pathlib import Path

from . import 路径, 切词
from .归属 import is_subagent

# bge-zh-v1.5 官方的查询指令，检索时才加，段落不加
QINSTR = "为这个句子生成表示以用于检索相关文章："

# 一段太长就切块，切了按最高分算回来；VEC_CHUNK / VEC_STRIDE 能换
CHUNK = 400
STRIDE = 320

_sess = None
_tok = None


def 模型目录():
    """模型在哪儿：默认 生产库/models/bge-small-zh，VEC_MODEL 能换（拿 small 和 base 对照）。"""
    return Path(os.environ.get("VEC_MODEL", str(路径.模型() / "bge-small-zh")))


def 索引路径():
    """向量池文件：默认 V3 沙箱的 index/emb.npz，VEC_INDEX 能换。"""
    显式 = os.environ.get("VEC_INDEX", "").strip()
    return Path(显式) if 显式 else 路径.向量()


def _块():
    """切块的长度和步长，每次问的时候才看环境变量（import 期不读）。

    2026-12-03 全审 59-y ②：步长非法会坑正文——大于块长时块与块之间漏字
    （`range(0, len, step)` 一跳跳过中间那截），等于 0 时 `range` 直接抛
    ValueError。这里把两个数夹回合法范围：块长至少为正，步长落在 (0, 块长]。
    宁可重叠，不许漏正文，也不许把建库/入箱带崩。
    """
    try:
        块 = int(os.environ.get("VEC_CHUNK", CHUNK))
    except (TypeError, ValueError):
        块 = CHUNK
    try:
        步 = int(os.environ.get("VEC_STRIDE", STRIDE))
    except (TypeError, ValueError):
        步 = STRIDE
    if 块 <= 0:
        块 = CHUNK
    if 步 <= 0 or 步 > 块:
        步 = 块
    return 块, 步


def _load():
    global _sess, _tok
    if _sess is not None:
        return _sess, _tok
    import onnxruntime as ort
    from tokenizers import Tokenizer
    模型 = 模型目录()
    model = 模型 / "model_quantized.onnx"
    if not model.exists():
        model = 模型 / "model.onnx"
    so = ort.SessionOptions()
    so.intra_op_num_threads = min(8, (os.cpu_count() or 4))
    _sess = ort.InferenceSession(str(model), so, providers=["CPUExecutionProvider"])
    _tok = Tokenizer.from_file(str(模型 / "tokenizer.json"))
    _tok.enable_truncation(max_length=512)
    _tok.enable_padding(pad_id=0, pad_token="[PAD]")
    return _sess, _tok


def encode(texts, is_query=False, batch=16):
    """一批文本 -> L2 归一化后的向量矩阵（float32）。用 CLS 位，跟 bge 官方一致。"""
    import numpy as np
    sess, tok = _load()
    prefix = QINSTR if is_query else ""
    out = []
    for i in range(0, len(texts), batch):
        chunk = [prefix + t for t in texts[i:i + batch]]
        encs = tok.encode_batch(chunk)
        ids = np.array([e.ids for e in encs], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        want = {i.name for i in sess.get_inputs()}
        if "token_type_ids" in want:
            feed["token_type_ids"] = np.zeros_like(ids)
        h = sess.run(None, feed)[0]           # last_hidden_state: (b, L, 512)
        v = h[:, 0, :]                        # CLS
        v = v / np.linalg.norm(v, axis=1, keepdims=True).clip(1e-9)
        out.append(v.astype(np.float32))
    return np.vstack(out) if out else np.zeros((0, 512), dtype=np.float32)


def chunks_of(text):
    """一段话切成几块（太长的话）。"""
    lo, step = _块()
    text = (text or "").strip()
    if len(text) <= lo:
        return [text] if text else []
    return [text[i:i + lo] for i in range(0, len(text), step) if text[i:i + lo].strip()]


def is_sub(s):
    """子代理判据：段头写了「子代理」，或正文是子代理回执。只认 归属 册，别处不抄。"""
    return (s.get("kind") or "") == "子代理" or is_subagent(s.get("text") or "")


def _文印(text):
    """正文指纹（SHA-1）：分数只许配它算分时的那份正文，同锚不算同正文。

    2026-12-03 全审 59-y ①：箱里的向量是拿箱里那份正文算的，语料里同锚可能是
    另一份正文（重切过、还没并库）。按「锚 + 正文指纹」认，两份才分得开。
    """
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()


def _parse_segments():
    段 = 切词.parse_segments()
    return [(a, s) for a, s in 段.items()]


def build(强=False):
    """给全部段落算坐标，写向量池。回一份账，不说话（话由 main 说）。"""
    import numpy as np
    idx = 索引路径()
    if idx.exists() and not 强:
        return {"重建": False, "已存在": str(idx)}
    t0 = time.time()
    segs = _parse_segments()
    anchors, texts, fps = [], [], []
    nsub = 0
    for a, s in segs:
        if is_sub(s):
            nsub += 1
            continue          # 子代理整批不进向量池（2026-11-08 木木订正：物理清零）
        # 2026-12-03 全审 65-p2 ①：每行向量绑它建向量时那份**整段正文**的指纹。
        # 同一个锚切出几块就记几份同一个指纹——块是从这份正文切出来的，重建前
        # 正文一换，这些块就都不许再配当前正文的分数。
        fp = _文印(s["text"])
        for c in chunks_of(s["text"]):
            anchors.append(a)
            texts.append(c)
            fps.append(fp)
    vecs = encode(texts)
    idx.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(idx, anchors=np.array(anchors), vecs=vecs,
                        fps=np.array(fps))
    return {"重建": True, "好了": str(idx), "段": len(segs), "子代理": nsub,
            "块": len(texts), "秒": round(time.time() - t0, 1),
            "MB": round(idx.stat().st_size / 1e6, 1)}


def search(q, k=8, floor=0.0):
    """按意思取前 k 段。没建池就回 err，不炸。"""
    import numpy as np
    idx = 索引路径()
    if not idx.exists():
        return {"err": "还没建向量池，先跑 main.py 建语义"}
    with np.load(idx, allow_pickle=True) as z:
        anchors, vecs = z["anchors"], z["vecs"]
        # 2026-12-03 全审 65-p2 ①：池里必须带每行建向量时那份正文的指纹。
        # 没有 fps 列的就是旧池——分不出「这份向量配的是哪份正文」，等于拿当前
        # 正文自己证自己。旧池一律判「要重建」并降级，不许当有效分用。
        池印 = [str(x) for x in z["fps"]] if "fps" in z.files else None
    if 池印 is None:
        return {"q": q, "segs": [], "floor": floor,
                "err": "向量池是旧格式（没有正文指纹列），这次不拿它算分——"
                       "先跑 main.py 建语义 --强 重建"}
    if len(池印) != len(anchors):
        return {"q": q, "segs": [], "floor": floor,
                "err": "向量池的指纹列跟向量行数对不上（%d 行 / %d 份指纹），"
                       "不敢拿它算分——先重建" % (len(anchors), len(池印))}
    印们 = list(池印)
    # 2026-11-29 暂存箱：刀落垒进箱的段，向量是进箱时顺手算的，写箱自己的小 npz。
    # 这里只把那一小份拼进来，主 emb.npz 一个字节都不改；没箱或箱里没向量就照旧。
    _箱锚 = set()
    _箱段 = {}
    try:
        from . import 暂存箱 as _箱册
        got = _箱册.读箱向量()
        _za, _zv = got[0], got[1]
        _zf = list(got[2]) if len(got) > 2 and got[2] is not None else None
        if _za and _zv is not None:
            # 2026-12-01 全审第 24 步第 1 条：同一个锚两边都有时，以主库为准。
            # 原来箱那份直接拼进来、两边取最高分，箱里重算过的向量能把主库那段顶上去；
            # 而正文又只从主语料取，箱独有的锚就落成空正文。现在两处一起堵：
            # ①主库有的锚，箱里那一块不参与排名；②箱独有的锚，正文从箱里取。
            主锚 = {str(a) for a in anchors}
            留 = [i for i, a in enumerate(_za) if str(a) not in 主锚]
            if 留:
                anchors = np.concatenate([anchors, np.array([_za[i] for i in 留])])
                vecs = np.concatenate([vecs, _zv[留]], axis=0)
                印们.extend([_zf[i] if _zf is not None and i < len(_zf) else ""
                            for i in 留])
                _箱锚 = {str(_za[i]) for i in 留}
                try:
                    _箱段 = {s["anchor"]: s for s in (_箱册.读箱().get("segs") or [])}
                except Exception:  # noqa: BLE001 —— 箱段读不动就只剩「自报 staged」，不掀翻检索
                    _箱段 = {}
    except Exception:  # noqa: BLE001 —— 箱子向量坏了只让语义少这一路，不掀翻检索
        _箱锚 = set()
        _箱段 = {}
    qv = encode([q], is_query=True)[0]
    sims = vecs @ qv
    segs = dict(_parse_segments())
    # 2026-12-03 全审 59-y ①：分数字典按「锚 + 正文指纹」存，不按锚存。
    # 每一行向量是在哪一份正文上算的，就跟那一份正文绑死：主库那批认语料正文，
    # 箱里那批认箱正文。同锚的另一份正文是别人的分数，不许拿来配自己的字。
    _语料印 = {a: _文印((s or {}).get("text")) for a, s in segs.items()}
    _箱印 = {a: _文印((s or {}).get("text")) for a, s in _箱段.items()}
    # 每段取自己最高的那一块（切过块的要还原成段）
    best = {}
    失配 = set()
    弃 = []
    弃锚 = set()
    for i, a in enumerate(anchors):
        a = str(a)
        pfp = 印们[i] if i < len(印们) else ""
        cur = _箱印.get(a) if a in _箱锚 else _语料印.get(a)
        # 只许用「池里指纹 == 当前正文指纹」的行。对不上就是没分：不拿别的正文
        # 去接这个分，并把这个锚报出来（失配表里一个锚只记一次）。
        if not pfp or cur is None or pfp != cur:
            失配.add(a)
            if a in _箱锚 and a not in 弃锚:
                弃锚.add(a)
                弃.append({"anchor": a, "源": "箱",
                           "因": "箱里没有算分时那份正文，这一份分不用"})
            continue
        s = float(sims[i])
        key = (a, pfp)
        if s > best.get(key, -9.0):
            best[key] = s
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    if floor > 0:
        ranked = [(k, s) for k, s in ranked if s >= floor]
    out = []
    for (a, fp), s in ranked:
        if a in _箱锚:
            源 = "箱"
            meta = _箱段.get(a)
        else:
            源 = "语料"
            meta = segs.get(a)
        # 对不上就不用这一份：箱里正文没读出来、或者语料里那个锚已经没正文了，
        # 分数就落不到任何一份正文上——宁可少一条，也不拿别的正文去接这个分。
        # 箱里落空的要报出来（staged 那条是箱的承诺，不能悄悄丢了）；主库陈旧到
        # 语料里连锚都没了的，丢掉这一条就行，不把整池失配都塞进结果里。
        if fp is None or not meta or not (meta.get("text") or "").strip() \
                or _文印(meta.get("text")) != fp:
            if 源 == "箱" and a not in 弃锚:
                弃锚.add(a)
                弃.append({"anchor": a, "源": 源,
                           "因": "箱里没有算分时那份正文，这一份分不用"})
            continue
        # 向量池本该没有子代理块；这里是第二道：万一索引是旧版建的，出口也不放行。
        if is_sub(meta):
            continue
        条 = {"anchor": a, "score": round(s, 3), "kind": meta.get("kind"),
              "time": meta.get("time"), "text": (meta.get("text") or "")[:160]}
        if 源 == "箱":
            条["staged"] = True      # 命中箱里的段，出口要自报「还没并进库」
        out.append(条)
        if len(out) >= k:
            break
    果 = {"q": q, "segs": out, "floor": floor}
    if 弃:
        果["弃"] = 弃
    if 失配:
        果["失配"] = sorted(失配)
    return 果
