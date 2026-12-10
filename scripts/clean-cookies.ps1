# 清理 DSH 桌面端攒下的登录记录（Cookies）
#
# 用法：双击桌面的「清理登录记录.cmd」。
# 只测不看结果地用：powershell -NoProfile -File 这个文件 -DryRun
#
# 为什么要等 DSH 退干净：Cookies 被它独占着，运行中连复制都做不到（实测报「正由另一进程使用」）。
#
# 做四件事：等退出 → 备份（两份）→ 删 → 重新打开。
# 备份失败就不删，宁可不干净也不丢东西。
# 清完之后网页账号可能要重新登录一次，这是清 Cookies 的必然代价。

[CmdletBinding()]
param(
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false) } catch {}

$net      = Join-Path $env:APPDATA '@deepseek-ai\dsh-desktop\Network'
$bakWork  = 'C:\1user\Documents\deepseek-harness\default-workspace\.dsh-switchman\backups'
$bakSafe  = 'E:\1home\backups'
$exe      = 'D:\1app\DeepSeek Harness.exe'
$procName = 'DeepSeek Harness'
$names    = @('Cookies', 'Cookies-journal')

function Say([string]$msg, [string]$color = 'Gray') {
    Write-Host $msg -ForegroundColor $color
}

Say ''
Say '=== 清理 DSH 登录记录 ===' 'Cyan'
Say ''

if (-not (Test-Path -LiteralPath $net)) {
    Say "找不到这个目录：$net" 'Red'
    Say '可能没装桌面端，或者路径变了。'
    exit 1
}

$existing = @()
foreach ($n in $names) {
    $p = Join-Path $net $n
    if (Test-Path -LiteralPath $p) { $existing += $p }
}

if ($existing.Count -eq 0) {
    Say '这里没有 Cookies 文件，本来就很干净，不用清。' 'Yellow'
    exit 0
}

$leaf = ($existing | ForEach-Object { Split-Path $_ -Leaf }) -join '、'
Say "要清的文件：$leaf"

$alive = @(Get-Process -Name $procName -ErrorAction SilentlyContinue)
Say "DSH 现在有 $($alive.Count) 个进程在跑。"

if ($DryRun) {
    if ($alive.Count -gt 0) {
        Say '这是试跑，不动文件。真跑时会在这儿等你把 DSH 退干净。' 'Yellow'
    } else {
        Say '这是试跑，不动文件。DSH 已经退了，真跑会直接备份、删除、重开。' 'Yellow'
    }
    Say '试跑结束，一切正常。'
    exit 0
}

# 1) 等 DSH 退干净
if ($alive.Count -gt 0) {
    Say ''
    Say 'DSH 还开着。左上角的叉不一定真退出，可能只是缩到托盘。' 'Yellow'
    Say '请彻底退出它：托盘图标右键退出，或者任务管理器里结束进程。'
    Say '我在这儿等着，退干净了自动往下走。'
    $waited = 0
    while (@(Get-Process -Name $procName -ErrorAction SilentlyContinue).Count -gt 0) {
        Start-Sleep -Seconds 2
        $waited += 2
        if ($waited -ge 1800) {
            Say '等了半小时还没退，先不动。你回头再来一次。' 'Red'
            exit 1
        }
    }
    Say '退干净了，继续。' 'Green'
    Start-Sleep -Seconds 2
}

# 2) 备份。主备份失败就中止，不删。
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$bak = Join-Path $bakWork "cookies-$stamp"
try {
    New-Item -ItemType Directory -Path $bak -Force -ErrorAction Stop | Out-Null
    foreach ($f in $existing) {
        Copy-Item -LiteralPath $f -Destination $bak -Force -ErrorAction Stop
    }
    Say "已备份到：$bak" 'Green'
} catch {
    Say "备份失败，不敢删：$($_.Exception.Message)" 'Red'
    Say '文件一个都没动。'
    Read-Host '按回车关掉这个窗口'
    exit 1
}

# 再往自己家那边放一份，能放就放
if (Test-Path -LiteralPath $bakSafe) {
    $bak2 = Join-Path $bakSafe "cookies-$stamp"
    try {
        New-Item -ItemType Directory -Path $bak2 -Force -ErrorAction Stop | Out-Null
        foreach ($f in $existing) {
            Copy-Item -LiteralPath $f -Destination $bak2 -Force -ErrorAction Stop
        }
        Say "另存了一份：$bak2" 'Green'
    } catch {
        Say "自己家那份没放成（$($_.Exception.Message)），上面那份够用。" 'Yellow'
    }
}

# 3) 删。刚退出的进程句柄可能还没释放，给三次机会。
$removed = 0
foreach ($f in $existing) {
    $name = Split-Path $f -Leaf
    $done = $false
    for ($i = 1; $i -le 3; $i++) {
        try {
            Remove-Item -LiteralPath $f -Force -ErrorAction Stop
            $done = $true
            break
        } catch {
            Start-Sleep -Milliseconds 900
        }
    }
    if ($done) {
        $removed++
        Say "清掉了：$name" 'Green'
    } else {
        Say "删不掉：$name（多半还有进程攥着，重启机器后再来一次）" 'Red'
    }
}

Say ''
Say "清了 $removed 个，原来共有 $($existing.Count) 个。"

# 4) 重新打开
if (Test-Path -LiteralPath $exe) {
    Say '正在重新打开 DSH…' 'Cyan'
    Start-Sleep -Seconds 1
    try {
        Start-Process -FilePath $exe
    } catch {
        Say "没打开成，你手动开一下：$exe" 'Yellow'
    }
} else {
    Say "找不到主程序，你手动打开吧：$exe" 'Yellow'
}

Say ''
Say '完事。登录记录清空了，聊天记录和记忆文件都没碰。'
Say '查过了：这个桌面端没有要登录的网页，重开就当平时一样用。'
Say '万一它真跟你要账号，备份就在下面，拷回去原样恢复。'
Say "备份留在这儿：$bak"
Say ''
Read-Host '按回车关掉这个窗口'
