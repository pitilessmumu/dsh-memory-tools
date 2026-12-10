# helper 契约（`POST /transcribe` 这一族）

2026-11-01 写。helper 是二夏的电池：转写、认字、摘要都在它身上，外壳（球 / dictation.py）只调它，绝不自带模型。

## 它是谁、怎么起来

- 监听 `127.0.0.1:8766`，由插件 `dsh-helper-kit` 按需 spawn（`ensure.mjs`）。**别用命令行手动起**——会被我的沙箱作业对象带走，活不长。
- 插件会传 `HELPER_PORT=8766`、`DSH_HELPER_MODEL=qwen2.5-7b-instruct`。服务自己默认端口 8765，所以手动起的实例插件不认。
- 版本 v0.5.0，模型 qwen2.5-7b-instruct（摘要用）/ sherpa SenseVoice（转写用，CPU）。
- 协议：HTTP/1.1，**每条响应都 `Connection: close`**，JSON 一律 UTF-8，请求体上限 8MB（超了 413）。

## 四个路由

| 路由 | 请求体 | 成功响应 |
|---|---|---|
| `GET /health` | 无 | `{ok, model, pipeline, version, pid, started_at, script_mtime}` |
| `POST /transcribe` | `{path}` | `{ok, text_head, chars, seconds, segments, empty_segments, elapsed, saved_path}` |
| `POST /ocr` | `{path, lang?, min_conf?}` | `{ok, text, chars, lines, dropped, width, height, elapsed, saved_path}` |
| `POST /digest` | `{text, focus?, max?}` | `{summary, hits, missed, chars_in, chars_out, saved_path}` |

- **`/transcribe` 的坑**：`text_head` 只有**前 300 字**，全文在 `saved_path` 指向的文件里。调用方必须读 `saved_path`，只拿 `text_head` 会截断长语音。
- `path` 给绝对路径最稳；相对路径按工作区根（`WORKSPACE`）解析。文件不存在 → 502 `找不到这个文件：<path>`。
- `lang` 默认 `ch`，可给 `en`；`min_conf` 默认 0.5。
- `digest` 的 `max` 夹在 60–3000，默认 600。
- `GET /probe` 给模型就绪细节；`POST /shutdown` 是让位（新版起来后让旧的退），调用方不用碰。

## 失败长什么样（全是 `{ok:false, error}`）

- 400：请求体空 / 不是合法 JSON / 不是 JSON 对象 / `path` 是空的。
- 413：请求体超 8MB。
- 502：业务异常（找不到文件、解码不了、模型报错），`ASRError` / `OCRError` / `LMError` 走这里。
- 500：服务内部崩了（`服务内部出错：...`）。
- 404：路由写错。
- 连不上（ConnectionRefused / 超时）＝ 服务没起来，不是请求写错。

## 调用方必须守的三条（木木 2026-11-01 21:00 定）

1. **用之前先探活**：`GET /health`，**3 秒超时**，看 `ok` 是不是 true。
2. **不能用就报告 + 停手**：不要录音、不要转写、不要继续；球会出低沉两下（520→400Hz）并显示「转写服务不在」；`orb.log` / `dictation.log` 记一行。
3. **绝不自造替代**：不许偷偷本地加载模型兜底，不许临时写一份替代实现，不许假装成功。

调用超时约定：探活 3 秒，`/transcribe`、`/ocr` 用 180 秒（长音频/大图）；`/digest` 用 180 秒。

## 现在的调用方

- `.dsh-switchman\dictation\orb.py`：`transcribe_text()`（:395），录音前 `begin_capture` 里先 `probe_helper()`。
- `.dsh-switchman\dictation\dictation.py`：`transcribe()`（键 F9 那套），2026-11-01 从「自带 sherpa」改成走 helper；`get_recognizer()` 保名不保实，只做探活。
- 上游插件（bili-watch、voice-scribe）各自带实现，归它们自己，不改也不许改。

## 已验过（别重复验）

- 2026-11-01 20:30 球：真音频走 helper，`orb.log` 出「helper 转写完成：40 字」。
- 2026-11-01 20:43 dictation.py：6.8 秒新闻 wav → 26 字（「各位村民，大家新年好。近期，湖北省武汉市等多个地区。」），本进程 `sys.modules` 里没有 `sherpa_onnx`；把 `HELPER_BASE` 指到死端口 8799 → `probe_helper` 回 False、`transcribe` 抛 RuntimeError，没兜底。
- 回归脚本：`.dsh-switchman\run\dictation-helper-test.py <wav>`（只调 `read_audio` + `transcribe`，不写出字、不碰 push.cmd）。

## 已知坑

- helper 里起子进程（worker、`lms.exe`）必须用 `pythonw.exe` + `CREATE_NO_WINDOW` + `STARTUPINFO(SW_HIDE)`，否则木木那边会闪一个黑窗口（2026-11-01 20:29 修过）。
- `pythonw.exe` 的 stdout 必须被管道或文件接住，否则 `sys.stdout is None`，worker 一跑就炸。
- helper 源码更新后它会自己退位（设计如此），别当成崩了。
