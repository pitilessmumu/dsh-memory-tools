# 插件 bili-watch 的本地语音转写（ASR）

## 做到什么地步

四条验收全过。

- venv：`C:\Users\user\.dsh\bili-watch\deps\.venv-asr`，Python 3.12.14，基础解释器是
  `C:\Users\user\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`。
- 包：插件脚本钉死的三件套 + 依赖 —— faster-whisper 1.2.1、av 15.1.0、ctranslate2 4.8.3
  （连带 huggingface-hub 2.4.0、tokenizers 0.23.3、onnxruntime 1.31.1、numpy 2.5.4）。
  探针 `python.exe -c "import faster_whisper; print(...)"` → exit 0，输出 `fw 1.2.1 ct2 4.8.3`。
- 模型：`Systran/faster-whisper-small` 走 hf-mirror（HF_ENDPOINT=https://hf-mirror.com、HF_HUB_DISABLE_XET=1），
  落盘 `deps\.hf-home\hub\models--Systran--faster-whisper-small\snapshots\536b0662742c02347bc0e980a01041f333bce120`，
  `.hf-home` 合计 463.7 MB。设 `HF_HUB_OFFLINE=1` 后仍能加载并转写，离线可用。
- 真转写：SAPI 合成 wav（22050 Hz、4.7 秒）→ ffmpeg 转 16 kHz 单声道 → `_bili-asr.py --model small --device auto`：
  exit 0，墙钟 3.05–4.31 秒，1 段、16 字、语种 zh，原文
  `今天天氣不錯,我們下午去海邊看看`（繁体是 whisper 中文的常态，词都对）。
- 默认 `--device auto` 实测：ctranslate2 探到 RTX 4070 → 试 cuda → 报
  `Library cublas64_12.dll is not found` → 自动回落 CPU 跑完，进程不退、不崩（没装 CUDA 库也安全）。
- 顺手补了 ffmpeg：`deps\ffmpeg.exe`（ffmpeg version N-128227-g4811625b5f-20261031）。
  `tools/look.mjs` 的 ASR 路径先 `findFfmpeg` 抽音轨再调 `_bili-asr.py`，原来 deps 里没有、PATH 上也没有 ——
  不补这一块，插件端到端转写根本走不到 venv。已实测 ffmpeg 抽 16k wav → ASR 全链通。
- helper 服务的转写路由（跟上面是两套东西）：`POST http://127.0.0.1:8766/transcribe`
  body `{"path": ...asr-test.wav}` → `ok:true`、`chars:17`、`seconds:4.7`、`elapsed:1.8`、
  `saved_path ...\.dsh-switchman\helper\transcripts\transcript-20261101-095648-asr-test.txt`，
  文字 `今天天气不错，我们下午去海边看看。`（helper 走的是另一条本地 ASR，服务 pid 175536，版本 0.5.0）。

## 踩了什么坑

- 本机没有 pwsh（只有 Windows PowerShell 5.1）：`pwsh -File` 直接 CommandNotFound。
  改成 `$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe -NoProfile -File ...`。
- 执行策略禁止跑 .ps1（PSSecurityException，UnauthorizedAccess）：当前 shell 里 `& script.ps1` 必被拒，
  必须起子进程并显式 `-ExecutionPolicy Bypass`。
- 插件的 `-PythonPath` 是半残的：`Get-PythonPlan` 认了它，但 `New-DepVenv` 的回退分支一律再调
  `Get-SystemPython`、不读 `plan.Exe`。本机既没有 py 启动器、也没有 uv，PATH 上只有 WindowsApps 存根，
  于是报「只找到应用商店的 Python 存根」，venv 一个都没建。绕法：给子进程 PATH 前面加上 3.12 的目录，
  让它按 PATH 自己找到真 python（脚本一行没改）。
- 3.14 与 `vcruntime140.dll` 那两个已知坑这次都没撞上：基础解释器是 3.12.14，import 一次就过，不用拷 DLL。
- 第一次把日志重定向进 `*>` 时，`& $ps ... *> log` 里的 `$ps` 变量在 `-File` 模式下正常展开；这一路没再出别的岔子。

## 做完没有

做完了（venv + faster_whisper + small 模型 + 真转写 + helper 路由，五项都实测通过）。

重装 / 回退办法：

- 重装就直接重跑 `-Target asr`（先跑 import 探针，能用就跳过，不会重复下载）；
  别加 `-Force`，那会覆盖重建。
- 装到一半失败时脚本自己把半成品 venv 改名成 `.venv-asr.old-<时间戳>` 留档（不递归删）。
  确认没用再手动删那个 `.old-*`。
- 想退回「纯字幕模式」：把 `.venv-asr` 目录改名即可，插件会走「无 venv」分支，不报错。
- 想要 GPU 加速（RTX 4070 在）：`-Target cuda` 再装 cuBLAS + cuDNN + nvrtc（约 500 MB），
  装完 auto 会真走 GPU、快 2–8 倍；不装功能一样，只慢一点，回落是脚本自己做的。
- 完整命令（含执行策略与 PATH 那道绕法）：

  ```
  powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass `
    -File "<插件>\scripts\fetch-deps.ps1" -Target asr -Gpu no -Mirror cn
  ```

  模型：同一脚本 `-Target model -Mirror cn`；ffmpeg：`-Target ffmpeg -Mirror cn`。
- 安装日志：`C:\Users\user\.dsh\bili-watch\deps\download.log`（每次 append）。
- 测试音频与转写产物：`.dsh-switchman\run\asr-test.wav`、`asr-test16k.wav`、`asr-out.txt`、`asr-out16k.txt`。
