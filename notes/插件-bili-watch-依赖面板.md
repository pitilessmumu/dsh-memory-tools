# dsh-bili-watch 依赖面板误报：诊断（2026-11-01，只诊断没动任何东西）

插件目录：`C:\Users\user\.dsh\profiles\desktop\node_modules\dsh-bili-watch`
行号都指那里面的 `index.js` / `client.js` / `tools\look.mjs`。

## 一句话结论

**服务器端探针早就全对了，四项（ffmpeg / ASR / 模型 / OCR）现在就是绿的。黄条是前端的一次性快照——它只在页面加载时取一次 `/status`，之后再不看第二眼。重载 GUI 页面即可，不用重启 DSH 本体。**

## 一、七项各自的探测代码（key / 函数 / 探什么）

数据来源统一是 `GET /api/bili-watch/status`：index.js:2291，`deps: await depRows(gpuNow)`（index.js:2299）。
`depRows()` 在 index.js:1474-1605，逐行造 7 个 row。

| key | 面板名 | 判定 | 探的是什么 | 缓存 |
|---|---|---|---|---|
| `ffmpeg` | ffmpeg（抽帧/取音轨） | index.js:1494-1506 | `resolveFfmpeg()` index.js:1476 → `ffmpegCands()` index.js:681-688：`BILI_WATCH_FFMPEG` env → `deps-config.json` 的 ffmpeg → `DEPS\ffmpeg.exe` → 裸名走 PATH（真跑 `-version`，timeout 1200ms） | `ffmpegProbeCache` 300 秒（index.js:689/699/712） |
| `ytdlp` | yt-dlp（通用 URL） | index.js:1507-1522 | 纯 `existsSync(DEPS\yt-dlp.exe)`（index.js:1482/1510）；版本 `ytdlpVersion()` index.js:1284-1299 跑 `--version` | 版本按 size+mtime 缓存 |
| `asr` | ASR 环境（本地转写） | index.js:1523-1537 | `venvAsr()` index.js:679 第一条存在的 python × `pyProbe(py,'import faster_whisper')`（index.js:1445-1471，真跑 `python -c`，timeout 15000） | `importCache` 5 分钟（index.js:1434），key = python路径 \| python.exe mtime \| 探针代码 |
| `ocr` | OCR 环境（画面文字） | index.js:1538-1550 | `venvOcr()` index.js:680 × `pyProbe(OCR_IMPORT_CODE)`（index.js:1438-1444：`find_spec` rapidocr_onnxruntime / rapidocr 后**真 `__import__`**） | 同上 |
| `model` | 转写模型（faster-whisper small） | index.js:1551-1560 | `hfHomes()` index.js:715 → 只看 `DEPS\.hf-home` **目录在不在**（index.js:1489），不查快照/文件完整性 | 无 |
| `cuda` | GPU 运行库（cuBLAS + cuDNN） | index.js:1573-1587 | `probeGpu()` index.js:1378-1427：① `nvidia-smi -L` 数卡 ② venv 里 `find_spec("nvidia")` ③ win32 下跑 `DEPS\_bili-asr.py --probe-gpu` 真 `ctypes` 加载 `cublas64_12.dll`。ok 判据只有 ③ `dllReady` | `_gpuCache` 5 分钟（index.js:1315），在飞复用 `_probePromise`，`_gpuSeq` 防旧结果盖新（:1318-1326） |
| `credential` | B 站登录凭证 | index.js:1588-1603 | `credState()` index.js:1014-1031 + `resolveCredPath()` index.js:380-397：`$DSH_HOME\bili-watch\credential.json` 优先，没有则从 `DEPS\credential.json`（legacy）迁移一次；四字段 `sessdata/bili_jct/buvid3/buvid4` 齐才 `ok`，超 30 天算 `expired` | 无 |

`DEPS` = `C:\Users\user\.dsh\bili-watch\deps`（`.deps-moved` 在，index.js:178-189 走包外那份）。
`projDir()` = `depsCfg().proj || DEPS`（index.js:369）；`deps-config.json` **不存在**，所以 projDir 就等于 DEPS，没有第二个路径参与。

## 二、四项为什么补了还报——逐项结论

决定性证据：直接打活的端点 `http://127.0.0.1:65408/api/bili-watch/status`（只读 GET），拿到的 `data.deps` 是：

```
ffmpeg      ok=True   C:\Users\user\.dsh\bili-watch\deps\ffmpeg.exe
ytdlp       ok=False  没找到，非 B 站 URL 不可用
asr         ok=True   C:\Users\user\.dsh\bili-watch\deps\.venv-asr\Scripts\python.exe
ocr         ok=True   C:\Users\user\.dsh\bili-watch\deps\.venv-ocr\Scripts\python.exe
model       ok=True   C:\Users\user\.dsh\bili-watch\deps\.hf-home
cuda        ok=False  检测到 1 块 NVIDIA 卡，但运行库没装好——装上转写快 2-8 倍
credential  ok=False  没登录，AI 字幕与部分接口不可用
```

**服务器端没有误报**：四项全 ok（cuda 的 False 是因为 `_bili-asr.py --probe-gpu` 真加载 cublas 失败——我们故意没装，符合预期）。

逐项：

- **ffmpeg**：该绿，而且已经绿。探测路径 `DEPS\ffmpeg.exe` 与我们装的位置**完全一致**，实测 `ffmpeg.exe -version` 回 `N-128227-g4811625b5f-20261031`。卡的不是探测，是前端不重取。
- **ASR 环境**：该绿，已经绿。`ok=True` 意味着插件自己的子进程真跑通了 `import faster_whisper`（pyProbe 的 `ok` 只可能来自退出码 0）。路径 `.venv-asr\Scripts\python.exe` 一致。
- **转写模型**：该绿，已经绿。判据只是 `.hf-home` 目录存在，我们在 `.hf-home\hub\models--Systran--faster-whisper-small\...` 那份直接被认。
- **OCR 环境**：该绿，已经绿。有意思的是它探的是 `.venv-ocr`（junction，LinkType=Junction → `.dsh-switchman\voice\.venv`），`existsSync` 跟穿 junction，所以 junction 不挡探测；`pyProbe` 真 `__import__` 两个 rapidocr 模块也都过了。

**真因（唯一）**：黄条 `OverlayBanner`（client.js:883-918）挂在 shell 浮层上，`useEffect(..., [])` 里 `jget('/status')` **只跑一次**（client.js:888-897），此后不轮询、不订阅、也不监听面板里那个「刷新」按钮——那个按钮刷新的是设置页自己的依赖列表（client.js:838），跟黄条是两个组件。所以黄条永远是**页面加载那一刻**的快照；那一刻七项全红，就一直显示「缺 7 个依赖」。

不是 TTL 缓存（最长 5 分钟），也不是安装位置对不上（四项路径逐条核过，一模一样）。

## 三、怎么才会重新探测

- **最小代价：重载 GUI 页面**（F5 / Ctrl+R，或关掉窗口再打开）。黄条重新挂载 → 重新 GET `/status` → 立刻显示真实状态（现在是「缺 3 个依赖」）。
- **不用重启 DSH 本体**：client.js / index.js 都没改过，重启是白花时间。
- **没有 HTTP 刷新路由**。`/api/bili-watch` 下只有 `/status`、`/config`、`/cache/pick`、`/cache/clear`、`/download`、`/delete`、`/login/qr`、`/login/poll`（index.js:2291-2406），没有一个能作废探测缓存。
- 服务器侧的探测缓存只能靠**等**：ffmpeg 300 秒、`importCache` 5 分钟、GPU 5 分钟。所以若「刚装完 5 分钟内」重载页面，那一项可能还是红的，再等一轮就好；已经装好超过 5 分钟的，重载即绿。
- 提醒：黄条上点过「不再提示」会把 `hintDismissed` 写进 `DEPS\ui-config.json`，以后永不弹（client.js:913-916）。现在该文件不存在 → 仍是 false。

## 四、剩下三项到底需不需要

- **yt-dlp：不需要**。只有「B 站以外的 URL」才用它。BV 号 / BV 链接走插件自己的 B 站接口：`api.bilibili.com/x/player/playurl`（look.mjs:1197 / 1347 / 1640）。`tools\look.mjs:3557` 那个「通用入口（yt-dlp）」是另一条路。我们只用 BV，用不到。
- **GPU 运行库：不需要**。`asrDevice` 默认 `auto`（index.js:258-261），`_bili-asr.py` 有 CUDA 就用、没有回落 CPU。CPU int8 已经实测能转。有卡（1 块）没库只是慢 2-8 倍，不值得为它下 500MB。
- **B 站登录凭证：可选，不是必须**。匿名就能跑（`deps\.anon-buvid3` 在，匿名 buvid 兜底）。缺它影响的是 AI 字幕和部分要登录的接口；没字幕时还能走本地 ASR，而 ASR 已经通了。所以它是「更省事」而不是「才能用」。
  - 凭证文件：`C:\Users\user\.dsh\bili-watch\credential.json`（`resolveCredPath()` index.js:378-397 的首选路径）。现在**两处都不存在**（`$DSH_HOME\bili-watch\` 和 `deps\`），所以 `state='missing'`。
  - 扫码入口就在插件面板里：设置 → bili-watch 依赖面板里的凭证行「去扫码登录」（client.js:186），或面板里的「扫码登录」区（client.js:666），二维码出来用手机 B 站 App 扫，轮询成功自动写上面那个文件（`/login/qr` + `/login/poll`，index.js:2388-2392）。

## 五、总判断

七项里我们**真正还差、且值得补的只有 B 站登录凭证这一项，而且它是可选的**；yt-dlp 和 GPU 运行库按现在用法不需要。ffmpeg / ASR 环境 / 转写模型 / OCR 环境这四项**现在就已经是绿的**，面板还报只是黄条没再看一眼——补完也不会自己变绿，必须重载一次 GUI 页面（或重开窗口）才会更新；不重载，它就永远显示页面加载那一刻的旧数字。
