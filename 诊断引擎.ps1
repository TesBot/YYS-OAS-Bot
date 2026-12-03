# YYJio 引擎连接诊断
# 用法：双击同目录下的「运行诊断.bat」，或在此文件上右键 → 使用 PowerShell 运行
# 结果写到桌面 YYJio诊断-<时间>.txt

$ErrorActionPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = [System.Text.Encoding]::GetEncoding(936) } catch { }

$report = New-Object System.Collections.Generic.List[string]
function Log([string]$text) {
    $report.Add($text) | Out-Null
    Write-Host $text
}
function Head([string]$text) {
    Log ''
    Log ('==== ' + $text + ' ====')
}
function Try-Run([string]$exe, [string[]]$argv) {
    try {
        $out = & $exe @argv 2>&1 | Out-String
        return $out.Trim()
    } catch {
        return 'ERR: ' + $_.Exception.Message
    }
}

Log ('YYJio 引擎连接诊断  ' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))
Log ('用户: ' + $env:USERNAME + '   系统: ' + (Get-CimInstance Win32_OperatingSystem).Caption + ' ' + [Environment]::OSVersion.Version)
Log ('会话: ' + ($env:SESSIONNAME))

# ---------- 1. 安装目录 ----------
Head '1. 安装目录'
$app = $null
$regPaths = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
)
foreach ($p in $regPaths) {
    Get-ItemProperty $p | Where-Object { $_.DisplayName -like '*YYJio*' } | ForEach-Object {
        $loc = $_.InstallLocation
        if ($loc -and (Test-Path (Join-Path $loc 'YYJio.exe'))) { $app = $loc }
    }
}
$candidates = @(
    (Join-Path $env:ProgramFiles 'YYJio'),
    (Join-Path ${env:ProgramFiles(x86)} 'YYJio'),
    (Join-Path $env:LOCALAPPDATA 'Programs\YYJio'),
    'D:\YYJio', 'E:\YYJio', 'F:\YYJio'
)
if (-not $app) {
    foreach ($c in $candidates) { if ($c -and (Test-Path (Join-Path $c 'YYJio.exe'))) { $app = $c; break } }
}
if (-not $app) {
    Get-Process -Name 'YYJio' | Select-Object -First 1 | ForEach-Object {
        if ($_.Path) { $app = Split-Path $_.Path -Parent }
    }
}
if ($app) {
    Log ('安装目录: ' + $app)
    $exe = Join-Path $app 'YYJio.exe'
    if (Test-Path $exe) {
        $v = (Get-Item $exe).VersionInfo
        Log ('主程序版本: ' + $v.FileVersion + ' / ' + $v.ProductVersion)
        Log ('主程序时间: ' + (Get-Item $exe).LastWriteTime)
    } else {
        Log '[错误] 目录里没有 YYJio.exe'
    }
} else {
    Log '[错误] 没找到安装目录（注册表、常见路径、运行中进程都没找到）'
}

$running = @(Get-Process -Name 'YYJio' )
Log ('正在运行的 YYJio 进程数: ' + $running.Count)

# ---------- 2. 引擎文件 ----------
Head '2. 引擎文件'
$engine = $null
if ($app) {
    $engine = Join-Path $app 'resources\engine'
    Log ('引擎目录: ' + $engine)
    $need = @(
        @{ p = 'gui\bridge.py'; name = '桥接脚本' },
        @{ p = 'engine_manifest.json'; name = '引擎清单' },
        @{ p = 'gui\static\app.js'; name = '静态前端' },
        @{ p = 'module\device\device.py'; name = '设备模块' }
    )
    foreach ($n in $need) {
        $f = Join-Path $engine $n.p
        if (Test-Path $f) {
            Log ('  ' + $n.name + ': 有 (' + $n.p + ')')
        } else {
            Log ('  [错误] 缺 ' + $n.name + ' (' + $n.p + ')')
        }
    }
    $mf = Join-Path $engine 'engine_manifest.json'
    if (Test-Path $mf) {
        try {
            $j = Get-Content $mf -Raw -Encoding UTF8 | ConvertFrom-Json
            Log ('  引擎清单版本: ' + $j.version)
        } catch {
            Log '  [警告] engine_manifest.json 解析失败'
        }
    }
}

# ---------- 3. 运行时 ----------
Head '3. Python 运行时'
$py = Join-Path $env:LOCALAPPDATA 'YYJio\runtime\python\python.exe'
Log ('期望路径: ' + $py)
if (Test-Path $py) {
    Log '  python.exe: 有'
    Log ('  ' + (Try-Run $py @('-c', "import sys;print('Python', sys.version.split()[0])")))
    Log ('  ' + (Try-Run $py @('-c', "import cv2, fastapi, uvicorn, psutil, adbutils, uiautomator2;print('deps OK')")))
    $rm = Join-Path (Split-Path $py -Parent) 'runtime_manifest.json'
    if (Test-Path $rm) {
        try {
            $j = Get-Content $rm -Raw -Encoding UTF8 | ConvertFrom-Json
            Log ('  运行时清单版本: ' + $j.version)
        } catch { Log '  [警告] runtime_manifest.json 解析失败' }
    } else {
        Log '  [警告] 缺 runtime_manifest.json（手动解压的包可能没有）'
    }
} else {
    Log '  [错误] 没找到 python.exe'
    $rt = Join-Path $env:LOCALAPPDATA 'YYJio\runtime'
    if (Test-Path $rt) {
        Log ('  运行时目录下有: ' + ((Get-ChildItem $rt | Select-Object -First 10 -ExpandProperty Name) -join ', '))
        if (Test-Path (Join-Path $rt 'python\python\python.exe')) {
            Log '  [提示] 多套了一层：缺运行时的话重装一次，别手动解压'
        }
    } else {
        Log ('  [错误] 连 ' + $rt + ' 都不存在')
    }
}

# ---------- 4. 端口与已有桥接 ----------
Head '4. 端口 22390'
$healthOk = $false; $listen = Get-NetTCPConnection -LocalPort 22390 -State Listen
if ($listen) {
    foreach ($c in $listen) {
        $p = Get-Process -Id $c.OwningProcess
        Log ('  监听中: PID ' + $c.OwningProcess + ' ' + $p.ProcessName + ' ' + $p.Path)
        if ($p.ProcessName -like 'python*') {
            Log ('  命令行: ' + (Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)").CommandLine)
        }
    }
    try {
        $healthOk = $true; $h = Invoke-WebRequest 'http://127.0.0.1:22390/api/health' -UseBasicParsing -TimeoutSec 3
        Log ('  /api/health: ' + $h.StatusCode + ' ' + $h.Content)
        try {
            $hj = $h.Content | ConvertFrom-Json
            if ($hj.root -and $engine -and ([IO.Path]::GetFullPath($hj.root).TrimEnd('\') -ne [IO.Path]::GetFullPath($engine).TrimEnd('\'))) {
                Log ('  [警告] 端口上的桥接跑的是另一个引擎：' + $hj.root + '  (当前安装: ' + $engine + ')')
                Log '         旧版本的桥接没退干净会一直占着 22390，新安装就连不上。结束上面那个 PID 再开 YYJio。'
            }
        } catch { }
    } catch {
        Log ('  [错误] 端口有监听但 /api/health 不通: ' + $_.Exception.Message)
        Log '         多半是残留的进程占着端口，按住上面那个 PID 结束它再开 YYJio。'
    }
} else {
    Log '  没有监听（YYJio 没把桥接拉起来）'
}

# ---------- 5. 手动拉起桥接 ----------
Head '5. 手动启动桥接（12 秒后关闭）'
if ($engine -and (Test-Path (Join-Path $engine 'gui\bridge.py')) -and (Test-Path $py)) {
    $out = Join-Path $env:TEMP 'yyjio-diag.out'
    $err = Join-Path $env:TEMP 'yyjio-diag.err'
    Remove-Item $out, $err -ErrorAction SilentlyContinue
    $proc = Start-Process -FilePath $py -ArgumentList @('-X','utf8','-B','gui\bridge.py','--port','22399') `
        -WorkingDirectory $engine -RedirectStandardOutput $out -RedirectStandardError $err -PassThru -WindowStyle Hidden
    Start-Sleep -Seconds 12
    try {
        $h = Invoke-WebRequest 'http://127.0.0.1:22399/api/health' -UseBasicParsing -TimeoutSec 3
        Log ('  /api/health: ' + $h.StatusCode + ' ' + $h.Content)
    } catch {
        Log ('  [错误] 桥接没起来: ' + $_.Exception.Message)
    }
    if (-not $proc.HasExited) { $proc.Kill() } else { Log ('  进程已退出，退出码 ' + $proc.ExitCode) }
    Log '  --- stderr ---'
    if (Test-Path $err) { (Get-Content $err -Raw -Encoding UTF8) -split "`r?`n" | Where-Object { $_.Trim() } | Select-Object -First 40 | ForEach-Object { Log ('  ' + $_) } } else { Log '  （空）' }
    Log '  --- stdout 末尾 ---'
    if (Test-Path $out) { (Get-Content $out -Raw -Encoding UTF8) -split "`r?`n" | Where-Object { $_.Trim() } | Select-Object -Last 20 | ForEach-Object { Log ('  ' + $_) } } else { Log '  （空）' }
} else {
    Log '  跳过（缺引擎目录或运行时）'
}

# ---------- 6. adb ----------
Head '6. adb 与设备'
$adb = Join-Path (Split-Path $py -Parent) 'Lib\site-packages\adbutils\binaries\adb.exe'
if (-not (Test-Path $adb)) { $adb = 'adb' }
Log ('adb: ' + $adb)
Log ('  ' + (Try-Run $adb @('devices', '-l')))

# ---------- 7. 配置与设置 ----------
Head '7. 配置与设置'
$settings = Join-Path $env:APPDATA 'YYJio\settings.json'
if (Test-Path $settings) {
    Log ('settings.json: ' + (Get-Content $settings -Raw -Encoding UTF8))
} else {
    Log ('没有 ' + $settings)
}
if ($engine) {
    $cfg = Join-Path $engine 'config'
    if (Test-Path $cfg) {
        Log ('引擎配置目录: ' + (($(Get-ChildItem $cfg -File | Select-Object -ExpandProperty Name) -join ', ')))
    }
    $logs = Join-Path $engine 'log\error'
    if (Test-Path $logs) {
        $latest = Get-ChildItem $logs -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($latest) { Log ('最近一次错误日志: ' + $latest.FullName) }
    }
}

# ---------- 小结 ----------
Head '小结'
if (-not $app) {
    Log '没找到安装目录 —— 先确认 YYJio 装在哪、是否装完整。'
} elseif (-not (Test-Path $py)) {
    Log '运行时没装到用户目录 —— 用安装包里的「导入运行时」重新导一次，别手动解压到别的路径。'
} elseif ($listen -and $healthOk -eq $false) {
    Log '端口被占但桥接没响应 —— 结束占用 22390 的进程（多半是上次没退干净的 python.exe），再开 YYJio。'
} elseif ($healthOk) {
    Log '这台机器上桥接能正常起来；如果界面仍提示连不上，把这份报告发给开发者。'
} else {
    Log '桥接拉不起来 —— 看第 5 节的 stderr，一般是缺依赖或引擎文件不全。'
}

# ---------- 落盘 ----------
$name = 'YYJio诊断-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.txt'
$file = Join-Path ([Environment]::GetFolderPath('Desktop')) $name
[System.IO.File]::WriteAllLines($file, $report, (New-Object System.Text.UTF8Encoding($true)))
Write-Host ''
Write-Host ('报告已保存: ' + $file)
Write-Host '把这个文件发给开发者即可。'
Start-Process notepad.exe $file
