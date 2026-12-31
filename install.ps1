<#
.SYNOPSIS
    DRGTranslate を Deep Rock Galactic にインストールします。

.DESCRIPTION
    - Deep Rock Galactic のインストール先を自動検出（Steam のライブラリを走査）
    - UE4SS が無ければ GitHub から取得して展開し、古ければ新しいバージョンに入れ替え（聞かずに行う）
    - mod フォルダを UE4SS の Mods 配下へコピーし、mods.txt に登録
    - settings.ini を用意し、通信フォルダを作成

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\install.ps1
    powershell -ExecutionPolicy Bypass -File .\install.ps1 -GamePath "G:\SteamLibrary\steamapps\common\Deep Rock Galactic"
#>

[CmdletBinding()]
param(
    [string]$GamePath,
    # 付けなくても UE4SS を入れるので、今は何もしない。以前の手順どおりに付けた人が止まらないように残してある
    [switch]$InstallUE4SS,
    [string]$UE4SSVersion = "v4.0.0",
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

# UE4SS が読むファイル（mods.txt / UE4SS-settings.ini）は BOM 無しの UTF-8 で書く。
# Windows PowerShell 5.1 の Set-Content -Encoding UTF8 は BOM を付けるが、ウィザード
# （setup_wizard.py）は付けない。2つのインストーラで同じバイト列になるようにそろえる
$Utf8NoBom = New-Object System.Text.UTF8Encoding $false
function Write-Lines($path, $lines) {
    [System.IO.File]::WriteAllLines($path, [string[]]@($lines), $Utf8NoBom)
}

# mods.txt は利用者が入れている他の MOD の一覧でもあるので、書き換える前に控えを取る
# （ウィザードと同じ）
function Save-ModsTxt($path, $lines) {
    if (Test-Path $path) { Copy-Item $path "$path.bak" -Force }
    Write-Lines $path $lines
}

# 配布 zip の SHA-256。上流がファイルを差し替えても気づけるように、展開する前に照合する。
# 版を上げるときは bridge/setup_wizard.py の UE4SS_SHA256 と一緒に更新する
$KnownUE4SSSha256 = @{
    "v4.0.0" = "251ad0d1381a241750e036f5918cbf2b5d7ec58ebc608cb2dd09d459d0c81e45"
    "v3.0.1" = "4b47d4bceddd2f561a4e395bfa00924ccfc945af576a2d0c613e6537846c57ec"
}
# UE4SS v4 の UE4SS.dll を読み込める、いちばん古い Visual C++ ランタイム。Steam がゲームと一緒に
# 入れるのは 14.28 で、これでは足りない。bridge/setup_wizard.py の RUNTIME_VERSION などと一緒に更新する
$RuntimeVersion = "14.29"
$RuntimeDll = "msvcp140_atomic_wait.dll"
$RuntimeUrl = "https://aka.ms/vc14/vc_redist.x64.exe"
# UE4SS の zip の中で、利用者が書き換えるファイル。入れ直すときも、すでにあれば残す。
# bridge/setup_wizard.py の UE4SS_USER_FILES と一緒に更新する
$UE4SSUserFiles = @("ue4ss\UE4SS-settings.ini", "ue4ss\Mods\mods.txt")
$ModName = "DRGTranslate"
# UE4SS に同梱のサンプル MOD（mods.txt で無効にする）
$SampleMods = @(
    "cheatmanagerenablermod",
    "actordumpermod",
    "consolecommandsmod",
    "consoleenablermod",
    "splitscreenmod",
    "linetracemod",
    "bpmodloadermod",
    "bpml_genericfunctions",
    "jsbluaprofilermod"
)
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

function Info($m) { Write-Host "[+] $m" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "[o] $m" -ForegroundColor Green }
function Warn($m) { Write-Host "[!] $m" -ForegroundColor Yellow }
function Die($m)  { Write-Host "[x] $m" -ForegroundColor Red; exit 1 }

function Find-DRG {
    $candidates = @()

    $steamPath = $null
    foreach ($key in @("HKCU:\Software\Valve\Steam", "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam")) {
        try {
            $p = (Get-ItemProperty -Path $key -ErrorAction Stop).SteamPath
            if ($p) { $steamPath = $p.Replace("/", "\"); break }
        } catch { }
    }

    $libraryRoots = @()
    if ($steamPath) {
        $libraryRoots += $steamPath
        $vdf = Join-Path $steamPath "steamapps\libraryfolders.vdf"
        if (Test-Path $vdf) {
            foreach ($line in Get-Content $vdf) {
                if ($line -match '"path"\s+"(.+?)"') {
                    $libraryRoots += $Matches[1].Replace("\\", "\")
                }
            }
        }
    }
    foreach ($drive in (Get-PSDrive -PSProvider FileSystem)) {
        $libraryRoots += (Join-Path $drive.Root "SteamLibrary")
    }

    foreach ($lib in ($libraryRoots | Select-Object -Unique)) {
        $p = Join-Path $lib "steamapps\common\Deep Rock Galactic"
        if (Test-Path (Join-Path $p "FSD\Binaries\Win64\FSD-Win64-Shipping.exe")) {
            $candidates += $p
        }
    }
    return ($candidates | Select-Object -Unique)
}

if (-not $GamePath) {
    Info "Deep Rock Galactic を探しています..."
    $found = @(Find-DRG)
    if ($found.Count -eq 0) {
        Die "見つかりませんでした。-GamePath でインストール先を指定してください。"
    }
    $GamePath = $found[0]
    if ($found.Count -gt 1) {
        Warn "複数見つかりました。1つ目を使います:"
        $found | ForEach-Object { Write-Host "      $_" }
    }
}

$Win64 = Join-Path $GamePath "FSD\Binaries\Win64"
if (-not (Test-Path (Join-Path $Win64 "FSD-Win64-Shipping.exe"))) {
    Die "Deep Rock Galactic のフォルダではないようです: $GamePath"
}
Ok "ゲーム: $GamePath"

# UE4SS.dll のあるフォルダ。v4 は Win64\ue4ss に、v3 は Win64 に入る。両方にあるときは
# ue4ss が使われる（v4 の dwmapi.dll が読む順）。ウィザードの ue4ss_dir と同じ
function Get-UE4SSDir {
    foreach ($dir in @((Join-Path $Win64 "ue4ss"), $Win64)) {
        if (Test-Path (Join-Path $dir "UE4SS.dll")) { return $dir }
    }
    return $null
}

# UE4SS が使っている設定ファイルや Mods の場所。UE4SS と同じく、UE4SS.dll のあるフォルダを
# 見て、無ければ Win64 を見る。ウィザードの find_ue4ss_item と同じ
function Find-UE4SSItem($name) {
    $dir = Get-UE4SSDir
    if (-not $dir) { $dir = Join-Path $Win64 "ue4ss" }
    foreach ($d in @($dir, $Win64)) {
        $p = Join-Path $d $name
        if (Test-Path $p) { return $p }
    }
    return $null
}

# UE4SS が $UE4SSVersion より古いか。v3.0.1 以前の DLL には版の情報が入っていないので 0.0.0 になる。
# ウィザードの ue4ss_outdated と同じ
function Test-UE4SSOutdated {
    $v = (Get-Item (Join-Path (Get-UE4SSDir) "UE4SS.dll")).VersionInfo
    $installed = [version]"$($v.FileMajorPart).$($v.FileMinorPart).$($v.FileBuildPart)"
    return $installed -lt ($UE4SSVersion.TrimStart("v") -as [version])
}

# この PC の Visual C++ ランタイムでは、$UE4SSVersion の UE4SS.dll を読み込めないか。
# ウィザードの runtime_outdated と同じ
function Test-RuntimeOutdated {
    if ($UE4SSVersion -like "v3.*") { return $false }  # v3 は 14.28 でも動く
    foreach ($dir in @($Win64, "$env:SystemRoot\Sysnative", "$env:SystemRoot\System32")) {
        $dll = Join-Path $dir $RuntimeDll
        if (Test-Path $dll) {
            $v = (Get-Item $dll).VersionInfo
            return [version]"$($v.FileMajorPart).$($v.FileMinorPart)" -lt [version]$RuntimeVersion
        }
    }
    return $true
}

# UE4SS.dll の入れ替えが途中で止まっていたら（.new が残っていたら）、前のものに戻す。
# ウィザードの undo_ue4ss_update と同じ
function Undo-UE4SSUpdate {
    foreach ($dir in @((Join-Path $Win64 "ue4ss"), $Win64)) {
        $dll = Join-Path $dir "UE4SS.dll"
        try {
            if (Test-Path "$dll.new") {
                if (-not (Test-Path $dll)) { Move-Item "$dll.bak" $dll }
                Remove-Item "$dll.new" -Force
            }
        } catch { }  # できなければ、次に動かしたときにまた試す
    }
}

# UE4SS の配布 zip を取ってきて、SHA-256 を照合してから展開する。できなければ例外を投げる
function Expand-UE4SS($dest) {
    $url = "https://github.com/UE4SS-RE/RE-UE4SS/releases/download/$UE4SSVersion/UE4SS_$UE4SSVersion.zip"
    $zip = Join-Path $env:TEMP "UE4SS_$UE4SSVersion.zip"
    Info "UE4SS $UE4SSVersion を取得します"
    Write-Host "      $url"
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    $want = $KnownUE4SSSha256[$UE4SSVersion]
    if ($want) {
        $got = (Get-FileHash -Path $zip -Algorithm SHA256).Hash.ToLower()
        if ($got -ne $want) {
            Remove-Item $zip -Force
            throw "ダウンロードした UE4SS の zip が想定のものと違います（SHA-256 が一致しません）。展開せずに止めました"
        }
        Ok "SHA-256 を確認しました"
    } else {
        Warn "UE4SS $UE4SSVersion の SHA-256 は登録されていないので、照合せずに展開します"
    }
    Expand-Archive -Path $zip -DestinationPath $dest -Force
    Remove-Item $zip -Force
}

# アンインストールは、UE4SS の確認・導入や UE4SS-settings.ini の書き換えより前に済ませる。
# 消すための実行で設定を書き換えないため、また UE4SS を先に消した人でも MOD を外せるようにするため
if ($Uninstall) {
    # UE4SS を手で入れ替えた人は、新旧両方の Mods に MOD が残っていることがあるので、両方から外す
    $ModsDirs = @(@("ue4ss\Mods", "Mods") | ForEach-Object { Join-Path $Win64 $_ } | Where-Object { Test-Path $_ })
    if ($ModsDirs.Count -eq 0) {
        Ok "Mods フォルダが無いので、外すものはありません"
        exit 0
    }
    foreach ($ModsDir in $ModsDirs) {
        $Dest = Join-Path $ModsDir $ModName
        $Backup = Join-Path $ModsDir "$ModName.bak"
        $ModsTxt = Join-Path $ModsDir "mods.txt"
        if (Test-Path $Dest) { Remove-Item $Dest -Recurse -Force; Ok "$ModName を削除しました: $Dest" }
        if (Test-Path $Backup) { Remove-Item $Backup -Recurse -Force; Ok "$ModName.bak（入れ直しのときの控え）を削除しました" }
        if (Test-Path $ModsTxt) {
            $lines = @(Get-Content $ModsTxt -Encoding UTF8)
            $kept = @($lines | Where-Object { $_ -notmatch "^\s*$ModName\s*:" })
            if ($kept.Count -lt $lines.Count) {
                Save-ModsTxt $ModsTxt $kept
                Ok "mods.txt から削除しました（元の内容は mods.txt.bak）"
            }
        }
    }
    $SettingsIni = Find-UE4SSItem "UE4SS-settings.ini"
    if ($SettingsIni) {
        Warn ("UE4SS-settings.ini の bUseUObjectArrayCache / GuiConsoleEnabled / EnableDumping は、" +
              "導入時に変えたままです。他の MOD のために戻したい場合は次のファイルを編集してください: $SettingsIni")
    }
    exit 0
}

$SampleOrOurs = $SampleMods + @("shared", "keybinds", $ModName, "$ModName.bak")
# 利用者が自分で入れた MOD（UE4SS 同梱のものと DRGTranslate を除く）。ウィザードの other_mods と同じ
function Get-OtherMods($dir) {
    @(Get-ChildItem $dir -Directory -ErrorAction SilentlyContinue |
      Where-Object { $SampleOrOurs -notcontains $_.Name } | ForEach-Object { $_.Name })
}

$updated = $false
$tmp = Join-Path $env:TEMP "UE4SS_$UE4SSVersion"
$RuntimeProblem = $null
if (Test-RuntimeOutdated) {
    $RuntimeProblem = "この PC の Visual C++ ランタイムが古く、UE4SS $UE4SSVersion を読み込めません。" +
                      "Microsoft の $RuntimeUrl を入れてから、もう一度実行してください"
}
Undo-UE4SSUpdate
$UE4SSDir = Get-UE4SSDir
# dwmapi.dll.new があれば、前に入れている途中で止まっている
if (-not $UE4SSDir -or (Test-Path (Join-Path $Win64 "dwmapi.dll.new"))) {
    Warn "UE4SS が入っていません。MOD の動作に必要なので入れます"
    if ($RuntimeProblem) { Die $RuntimeProblem }  # 入れると、ゲームが起動しなくなる
    $dlls = @("ue4ss\UE4SS.dll", "dwmapi.dll")
    try {
        Expand-UE4SS $tmp
        foreach ($rel in $UE4SSUserFiles) {
            $fresh = Join-Path $tmp $rel
            if ((Test-Path (Join-Path $Win64 $rel)) -and (Test-Path $fresh)) { Remove-Item $fresh -Force }
        }
        # v4 の dwmapi.dll は、UE4SS.dll を読み込めないとゲームを終わらせる。途中で失敗しても
        # ゲームが起動できるように、最後に置く。UE4SS.dll はその直前。2つとも .new に書き終えてから、
        # 名前を変えて置く。ウィザードの extract_ue4ss と同じ
        if (-not (Test-Path (Join-Path $tmp $dlls[0]))) { $dlls[0] = "UE4SS.dll" }  # v3 の zip
        foreach ($rel in $dlls) { Move-Item (Join-Path $tmp $rel) (Join-Path $tmp "$rel.new") }
        Get-ChildItem $tmp | Copy-Item -Destination $Win64 -Recurse -Force
        foreach ($rel in $dlls) {
            $dll = Join-Path $Win64 $rel
            Move-Item "$dll.new" $dll -Force
            # ウイルス対策ソフトがすぐに隔離することがある
            if (-not (Test-Path $dll)) { throw "$rel を置けませんでした" }
        }
    } catch {
        $reason = $_.Exception.Message
        # UE4SS.dll を残すと、次は導入済みとみなされ、dwmapi.dll が無いままになる
        foreach ($rel in @($dlls[0], "$($dlls[0]).new", "dwmapi.dll.new")) {
            Remove-Item (Join-Path $Win64 $rel) -Force -ErrorAction SilentlyContinue
        }
        Warn "UE4SS を入れられませんでした: $reason"
        Write-Host ""
        Write-Host "  https://github.com/UE4SS-RE/RE-UE4SS/releases から UE4SS_$UE4SSVersion.zip を"
        Write-Host "  ダウンロードし、中身を次のフォルダへ展開してください:"
        Write-Host "    $Win64" -ForegroundColor White
        Write-Host ""
        Die "UE4SS の導入後にもう一度実行してください。"
    } finally {
        if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
    }
    Ok "UE4SS を展開しました: $Win64"
    # DLL だけ消して入れ直した人など。前の配置の MOD は、黙って読まれなくなる
    $unused = Join-Path $Win64 "Mods"
    $left = @(Get-OtherMods $unused)
    if ($left.Count -gt 0) {
        Warn ("$unused にある MOD（" + ($left -join ", ") + "）は読み込まれません。使うときは " +
              (Find-UE4SSItem "Mods") + " へ移し、そこの mods.txt にも書いてください")
    }
} elseif (Test-UE4SSOutdated) {
    # UE4SS.dll だけを、置き場所は前のまま入れ替える。MOD は前のバージョンでも動くので、できなければ
    # 今のまま続ける。理由も含めて、ウィザードの replace_ue4ss_dll と同じ
    $dll = Join-Path $UE4SSDir "UE4SS.dll"
    try {
        if ($RuntimeProblem) { throw $RuntimeProblem }
        Expand-UE4SS $tmp
        Copy-Item (Join-Path $tmp "ue4ss\UE4SS.dll") "$dll.new" -Force
        Move-Item $dll "$dll.bak" -Force
        Move-Item "$dll.new" $dll
        Ok "UE4SS を $UE4SSVersion に更新しました（前の UE4SS.dll は .bak に残しました）"
        $updated = $true
    } catch {
        $reason = $_.Exception.Message
        # .new がウイルス対策ソフトに隔離されて消えていると、Undo-UE4SSUpdate では戻らない
        try { if (-not (Test-Path $dll)) { Move-Item "$dll.bak" $dll } } catch { }
        Undo-UE4SSUpdate
        Warn "UE4SS を $UE4SSVersion に更新できませんでした: $reason（前のバージョンのまま続けます）"
    } finally {
        if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
    }
} elseif ($RuntimeProblem) {
    Warn $RuntimeProblem
}

$ModsDir = Find-UE4SSItem "Mods"
if (-not $ModsDir) {
    $ModsDir = Join-Path (Get-UE4SSDir) "Mods"
    New-Item -ItemType Directory -Path $ModsDir -Force | Out-Null
}
Ok "Mods フォルダ: $ModsDir"
$others = @(Get-OtherMods $ModsDir)
if ($updated -and $others.Count -gt 0) {
    Warn ("ほかの MOD（" + ($others -join ", ") + "）は、UE4SS $UE4SSVersion に対応したバージョンが必要なことが" +
          "あります。ゲームが落ちたり MOD が動かなくなったりしたら、その MOD の新しいバージョンを入れてください")
}

$SettingsIni = Find-UE4SSItem "UE4SS-settings.ini"
if ($SettingsIni) {
    $safe = @{
        "bUseUObjectArrayCache" = "false"
        "GuiConsoleEnabled"     = "0"
        "EnableDumping"         = "0"
    }
    $changed = @()
    $iniLines = @(Get-Content $SettingsIni -Encoding UTF8)
    for ($i = 0; $i -lt $iniLines.Count; $i++) {
        $key = ($iniLines[$i] -split "=", 2)[0].Trim()
        if ($safe.ContainsKey($key)) {
            $want = $safe[$key]
            if ((($iniLines[$i] -split "=", 2)[1]).Trim() -ne $want) {
                $iniLines[$i] = "$key = $want"
                $changed += "$key=$want"
            }
        }
    }
    if ($changed.Count -gt 0) {
        Write-Lines $SettingsIni $iniLines
        Ok ("UE4SS を安全な設定にしました（" + ($changed -join ", ") + "）")
    }
}

$Dest = Join-Path $ModsDir $ModName
$ModsTxt = Join-Path $ModsDir "mods.txt"

$Src = Join-Path $Root "mod\$ModName"
if (-not (Test-Path $Src)) { Die "mod フォルダが見つかりません: $Src" }

# 既存の MOD は消さずに .bak へ退避し、コピーに失敗したら戻す（ウィザードと同じ手順）。
# UE4SS は enabled.txt のあるフォルダを MOD として読み込むので、退避したものは無効にしておく
$Backup = Join-Path $ModsDir "$ModName.bak"
$parked = $false
if (Test-Path $Dest) {
    Info "既存の $ModName を更新します"
    if (Test-Path $Backup) { Remove-Item $Backup -Recurse -Force }
    Move-Item $Dest $Backup
    $flag = Join-Path $Backup "enabled.txt"
    if (Test-Path $flag) { Move-Item $flag "$flag.off" -Force }
    $parked = $true
    Ok "既存の MOD は $ModName.bak に退避しました（編集した config.lua もここに残ります）"
}
try {
    Copy-Item $Src $Dest -Recurse -Force
} catch {
    if ($parked) {
        if (Test-Path $Dest) { Remove-Item $Dest -Recurse -Force -ErrorAction SilentlyContinue }
        Move-Item $Backup $Dest
        $flag = Join-Path $Dest "enabled.txt.off"
        if (Test-Path $flag) { Move-Item $flag (Join-Path $Dest "enabled.txt") -Force }
        Warn "コピーに失敗したので、前の MOD を元に戻しました"
    }
    Die "MOD のコピーに失敗しました: $($_.Exception.Message)（ゲームを閉じてからもう一度実行してください）"
}
Ok "mod をコピーしました: $Dest"

if (-not (Test-Path $ModsTxt)) { New-Item -ItemType File -Path $ModsTxt -Force | Out-Null }
$lines = @(Get-Content $ModsTxt -Encoding UTF8 -ErrorAction SilentlyContinue)
$registered = $false
$disabled = @()
# @() で囲まないと、mods.txt が1行だけのとき配列でなく文字列になり、
# 下の += が文字列の連結になって mods.txt が壊れる
$lines = @($lines | ForEach-Object {
    $s = $_.Trim()
    if ($s -eq "" -or $s.StartsWith(";") -or (-not $s.Contains(":"))) { return $_ }
    $name = ($s -split ":", 2)[0].Trim()
    if ($name.ToLower() -eq $ModName.ToLower()) {
        $script:registered = $true
        return "$ModName : 1"
    }
    if ($SampleMods -contains $name.ToLower()) {
        if ((($s -split ":", 2)[1]).Trim() -ne "0") { $script:disabled += $name }
        return "$name : 0"
    }
    return $_
})
if (-not $registered) { $lines += "$ModName : 1" }
Save-ModsTxt $ModsTxt $lines
Ok "mods.txt に登録しました（$ModName : 1）"
if ($disabled.Count -gt 0) {
    Ok ("同梱サンプル MOD を無効化しました（" + ($disabled -join ", ") + "）")
}

$IpcDir = Join-Path $env:APPDATA "DRGTranslate"
New-Item -ItemType Directory -Path $IpcDir -Force | Out-Null
Ok "通信フォルダ: $IpcDir"

$cfg = Join-Path $Root "settings.ini"
$example = Join-Path $Root "settings.example.ini"
if (-not (Test-Path $cfg)) {
    Copy-Item $example $cfg
    Ok "settings.ini を作成しました"
} else {
    Info "settings.ini は既にあるのでそのままにします"
}

$py = $null
foreach ($c in @("py", "python", "python3")) {
    if (Get-Command $c -ErrorAction SilentlyContinue) { $py = $c; break }
}
if (-not $py) {
    Warn "Python が見つかりません。https://www.python.org/downloads/ から 3.10 以降を入れてください"
} else {
    Ok "Python: $py"
}

Write-Host ""
Write-Host "=== インストール完了 ===" -ForegroundColor Green
Write-Host ""
Write-Host " 1. settings.ini を開いてAPIキーを設定する" -ForegroundColor White
Write-Host "      $cfg"
Write-Host "      日本語以外で使うなら、言語の設定も書いてください"
Write-Host "      （README の「言語を変える」。ウィザードに任せるなら --setup）"
Write-Host " 2. run_bridge.bat を実行して翻訳プロセスを起動する"
Write-Host " 3. Deep Rock Galactic を起動する"
Write-Host " 4. チャットで動作確認（ゲーム中は F9 で翻訳のON/OFF）"
Write-Host ""
