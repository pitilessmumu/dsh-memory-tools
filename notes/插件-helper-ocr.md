# 插件：helper 的 OCR（2026-11-01 做完）

## 做到什么地步
- 插件侧 
unOcr() 本来就完整（POST 127.0.0.1:8766/ocr，body {path, lang}，lang=ch|en，超时 180s），**一行没改**。
- 服务侧 helper_service\helper_server.py 加了 13 行「认不出字不许回 ok:true」的判断 + 4 行超时常量（单图 180→30 秒）。
- 依赖 
apidocr_onnxruntime 1.4.4（连带 onnxruntime 1.31.1、opencv、Pillow，约 210MB）装进 .dsh-switchman\voice\.venv——OCR 子进程用这个解释器，服务本体仍只用标准库。
- 验收（我自己打的）：真截图 1146×640 → 316 字/9 行/3.1 秒；不存在路径回 502；health 正常；digest 回归正常。

## 踩了什么坑
- **症状**：调 /ocr 一直报「RapidOCR 没装好」。查法：先看 8766 的 health 和 os 里包在不在。**修法**：不是代码缺，是依赖没装。以后遇到「某某没装好」，先确认哪一层缺（路由在、CLI 在、包不在）。
- venv 选错就白装：ocr_cli.py 用 oice\.venv 起子进程，装到别的解释器里照样 import 不到。
- 空结果冒充成功是老毛病：现在没认出一个字就回 502 带尺寸信息，不再回空串。

## 做完没有
做完了。回退：E:\家里备份\backups\helper_server.py.20261101-095047.bak 盖回 → 杀 8766 进程 → 下次工具调用自动拉新壳。