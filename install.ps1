<#
.SYNOPSIS
    DRGTranslate を Deep Rock Galactic にインストールします。

.DESCRIPTION
    - Deep Rock Galactic のインストール先を自動検出（Steam のライブラリを走査）
    - UE4SS の有無を確認（-InstallUE4SS を付けると GitHub から取得して展開）
    - 以前このスクリプトが入れた古い UE4SS は、-UpdateUE4SS を付けたときだけ更新
    - mod フォルダを UE4SS の Mods 配下へコピーし、mods.txt に登録
    - settings.ini を用意し、通信フォルダを作成

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\install.ps1
    powershell -ExecutionPolicy Bypass -File .\install.ps1 -InstallUE4SS
    powershell -ExecutionPolicy Bypass -File .\install.ps1 -UpdateUE4SS
    powershell -ExecutionPolicy Bypass -File .\install.ps1 -GamePath "G:\SteamLibrary\steamapps\common\Deep Rock Galactic"
#>

[CmdletBinding()]
param(
    [string]$GamePath,
    [switch]$InstallUE4SS,
    [switch]$UpdateUE4SS,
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
# 以前の DRGTranslate が入れていた UE4SS.dll の SHA-256。v3 の DLL には版の情報が入って
# いないので、中身で見分ける。ここに無い DLL（利用者が自分で入れた版など）には触らない。
# bridge/setup_wizard.py の UE4SS_OLD_DLLS と一緒に更新する
$OldUE4SSDll = @{
    "8ac18fbffc1ef96b0662d4a2d537b3f224c26d65caaba7989a9404c566102b26" = "v3.0.1"
}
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

# UE4SS の配布 zip を取ってきて、SHA-256 を照合してから展開する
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
            Die "ダウンロードした UE4SS の zip が想定のものと違います（SHA-256 が一致しません）。展開せずに止めました。"
        }
        Ok "SHA-256 を確認しました"
    } else {
        Warn "UE4SS $UE4SSVersion の SHA-256 は登録されていないので、照合せずに展開します"
    }
    Info "展開先: $dest"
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

$UE4SSDir = Get-UE4SSDir
if ($UE4SSDir) {
    $old = $OldUE4SSDll[(Get-FileHash (Join-Path $UE4SSDir "UE4SS.dll") -Algorithm SHA256).Hash.ToLower()]
    if ($old -and -not $UpdateUE4SS) {
        Info "UE4SS は以前の版（$old）です。このままでも動きます。$UE4SSVersion に上げるときは -UpdateUE4SS を付けてください（ほかの MOD を入れているなら、その版で動くか確かめてから）"
    } elseif ($old) {
        # 前の配置のまま、UE4SS.dll と dwmapi.dll だけを入れ替える。zip をそのまま展開すると
        # Win64\ue4ss ができて、Win64\Mods に入れてある他の MOD が黙って読まれなくなる。
        # ウィザードの replace_ue4ss_dlls と同じ
        $tmp = Join-Path $env:TEMP "UE4SS_$UE4SSVersion"
        $parked = @()
        try {
            Expand-UE4SS $tmp
            foreach ($rel in @("ue4ss\UE4SS.dll", "dwmapi.dll")) {
                $new = Join-Path $tmp $rel
                $current = Join-Path $UE4SSDir (Split-Path -Leaf $rel)
                if (Test-Path $current) { Move-Item $current "$current.bak" -Force; $parked += $current }
                Copy-Item $new $current
            }
        } catch {
            foreach ($current in $parked) { Move-Item "$current.bak" $current -Force }
            Die "UE4SS を更新できませんでした: $($_.Exception.Message)（$old のままです）"
        } finally {
            if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
        }
        Ok "UE4SS を $old から $UE4SSVersion に更新しました（前の DLL は .bak に残しました）"
    } elseif ($UpdateUE4SS) {
        Info "入っている UE4SS は、DRGTranslate が以前入れた版ではないので、そのままにします"
    }
} else {
    if ($InstallUE4SS) {
        Expand-UE4SS $Win64
        Ok "UE4SS を展開しました"
        # DLL だけ消して入れ直した人など。前の配置の MOD は、黙って読まれなくなる
        $unused = Join-Path $Win64 "Mods"
        $known = $SampleMods + @("shared", "keybinds", $ModName, "$ModName.bak")
        $left = @(Get-ChildItem $unused -Directory -ErrorAction SilentlyContinue |
                  Where-Object { $known -notcontains $_.Name } | ForEach-Object { $_.Name })
        if ($left.Count -gt 0) {
            Warn ("$unused にある MOD（" + ($left -join ", ") + "）は読み込まれません。使うときは " +
                  (Find-UE4SSItem "Mods") + " へ移し、そこの mods.txt にも書いてください")
        }
    } else {
        Warn "UE4SS が見つかりません。"
        Write-Host ""
        Write-Host "  次のどちらかを行ってください:" -ForegroundColor Yellow
        Write-Host "   (a) このスクリプトを -InstallUE4SS 付きで実行して自動導入する"
        Write-Host "   (b) https://github.com/UE4SS-RE/RE-UE4SS/releases から UE4SS_$UE4SSVersion.zip を"
        Write-Host "       ダウンロードし、中身を次のフォルダへ展開する:"
        Write-Host "       $Win64" -ForegroundColor White
        Write-Host ""
        Die "UE4SS の導入後にもう一度実行してください。"
    }
}

$ModsDir = Find-UE4SSItem "Mods"
if (-not $ModsDir) {
    $ModsDir = Join-Path (Get-UE4SSDir) "Mods"
    New-Item -ItemType Directory -Path $ModsDir -Force | Out-Null
}
Ok "Mods フォルダ: $ModsDir"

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
