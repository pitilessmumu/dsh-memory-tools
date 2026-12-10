# coding: utf-8
# DECISION: 真调用住这一册、route 的终判反过来问这里，全库只这一册拿密钥连外网 | when: 2026-11-13 | cause: 原来这册是壳，把工地根插进 sys.path 借 route.chat，等于册反过来咬工地根，主程序那条路走不通
"""外呼：跟外面模型说话。全库只有这一册拿密钥、连外网。

2026-11-13 拆开的咬点：原来这一册是个壳——它把工地根插进 sys.path，再借 route.chat
用。那等于册反过来咬工地根上那份路由，主程序那条路上根本走不通。现在真调用住在
这一册，route 的终判反过来问这里；册里再无一处动 sys.path。

智谱是「领来的鸡蛋」：能领是本事，但它是别人的粮仓——地址、模型名、密钥只在这
一册里写一遍，换供应商、换模型只动这里。
"""
import json
import urllib.request

from . import 回话, 路径

地址 = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
模型 = "glm-5.3-flash"


def _读密钥():
    """读 key，同时把配置状态带出来：(key 或 None, {"状态", "路径", "原因"})。

    「未配置」（文件不在 / 文件是空的）和「读失败」（文件在但读不出来）分开报，
    不合并成一句「读不到」——上层要靠这个分清该去配，还是该去查权限/编码。
    """
    p = ""
    try:
        p = 路径.密钥()
        if not p.is_file():
            return None, {"状态": "未配置", "路径": str(p), "原因": "密钥文件不存在"}
        k = p.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None, {"状态": "未配置", "路径": str(p), "原因": "密钥文件不存在"}
    except Exception as e:
        return None, {"状态": "读失败", "路径": str(p),
                      "原因": "%s: %s" % (type(e).__name__, e)}
    if not k:
        return None, {"状态": "未配置", "路径": str(p), "原因": "密钥文件是空的"}
    return k, {"状态": "ok", "路径": str(p), "原因": ""}


def 配置状态():
    """智谱的配置状态，给上层看：{"状态": "ok" / "未配置" / "读失败", "路径", "原因"}。"""
    return _读密钥()[1]


def 密钥(告警=None):
    """智谱那把 key，在场地下面的 secrets 里。没有就返回 None，不炸。

    读不到时按「未配置」/「凭据读失败」两种说法分开记进 告警（有表才记）。
    """
    k, 状态 = _读密钥()
    if 状态["状态"] != "ok":
        回话.记(告警, "智谱%s（%s）：%s；按无密钥处理"
                % (状态["状态"], 状态["原因"], 状态["路径"] or "路径未知"))
    return k


def chat(prompt, timeout=60, temperature=0.2, 告警=None):
    """问一句，回一段话；没密钥、连不上就回 None（调用方按「终判不可用」处理）。"""
    k = 密钥(告警=告警)
    if not k:
        return None
    body = json.dumps({"model": 模型, "messages": [{"role": "user", "content": prompt}],
                       "temperature": temperature}).encode("utf-8")
    req = urllib.request.Request(地址, data=body, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + k})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8"))
        return d["choices"][0]["message"]["content"]
    except Exception as e:
        # 这是诊断，不是对人说话（人话在 main 里说）。不许装成「没有答案」：
        # 回 None 表示这次没答案，失败原因随 告警 表带回去。
        回话.记(告警, "问智谱失败（%s），按无答案处理" % type(e).__name__)
        return None


def 问智谱(话, 超时=300, 告警=None):
    """把一段话发给智谱，回一段答案。会花额度，不问就别调。"""
    return chat(话, timeout=超时, 告警=告警)
