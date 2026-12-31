"""初回セットアップの対話ウィザード。

exe（PyInstaller）から起動される想定で、次を順に案内する。

  1. 自分の言語を選んでもらう（以降の案内はその言語で出す）
  2. Deep Rock Galactic を探す
  3. UE4SS を導入する
  4. MOD をコピーして mods.txt に登録する
  5. 翻訳サービスを選んで APIキーを入力してもらう
  6. 実際に1回翻訳して疎通を確認する

言語を最初に聞くのは、2番目以降の案内文をその言語で出すため。選んだ言語は
settings.ini の DRGT_UI_LANG に残るので、2回目以降の起動でも同じ言語で出る。

ソースから `python bridge/drg_bridge.py --setup` でも同じものが動く。
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import re
import shutil
import struct
import subprocess
import urllib.request
import zipfile

import i18n
from i18n import t

UE4SS_VERSION = "v4.0.0"
# 上の版の配布 zip の SHA-256。上流がファイルを差し替えても気づけるように、展開する前に
# 照合する。版を上げるときは install.ps1 の $KnownUE4SSSha256 と一緒に更新する
UE4SS_SHA256 = "251ad0d1381a241750e036f5918cbf2b5d7ec58ebc608cb2dd09d459d0c81e45"
UE4SS_URL = (
    "https://github.com/UE4SS-RE/RE-UE4SS/releases/download/"
    f"{UE4SS_VERSION}/UE4SS_{UE4SS_VERSION}.zip"
)
# 上の版の UE4SS.dll を読み込める、いちばん古い Visual C++ ランタイム。Steam がゲームと一緒に
# 入れるのは 14.28 で、これでは足りない。install.ps1 の $RuntimeVersion などと一緒に更新する
RUNTIME_VERSION = (14, 29)
RUNTIME_DLL = "msvcp140_atomic_wait.dll"
RUNTIME_URL = "https://aka.ms/vc14/vc_redist.x64.exe"
# DLL に埋め込まれている版の情報（VS_FIXEDFILEINFO）の先頭。このすぐ後ろに版の番号が続く
DLL_VERSION_MARK = b"\xbd\x04\xef\xfe\x00\x00\x01\x00"
# UE4SS の zip の中で、利用者が書き換えるファイル。入れ直すときも、すでにあれば残す。
# install.ps1 の $UE4SSUserFiles と一緒に更新する
UE4SS_USER_FILES = ("ue4ss/UE4SS-settings.ini", "ue4ss/Mods/mods.txt")
MOD_NAME = "DRGTranslate"
GAME_EXE = "FSD-Win64-Shipping.exe"

LANGUAGES = i18n.LANGUAGES

BASE_LANGUAGES = ["ja", "en", "ko", "zh"]

# 受信の訳の行頭に付ける目印。ゲーム内に出るので、その言語の人が読めるもの。
# ここに無い言語は [TL]（77e34d8 で、読めない [訳] が毎行付くのをやめた）
INCOMING_LABELS = {"ja": "[訳]"}

PROVIDERS = [
    ("deepl", "DeepL", "DEEPL_AUTH_KEY", "https://www.deepl.com/pro-api",
     "w.provider.deepl"),
    ("openai", "OpenAI", "OPENAI_API_KEY", "https://platform.openai.com/api-keys",
     "w.provider.openai"),
    ("claude", "Claude", "ANTHROPIC_API_KEY", "https://platform.claude.com/settings/keys",
     "w.provider.claude"),
]


def title(text: str) -> None:
    print()
    print("=" * 64)
    print(f"  {text}")
    print("=" * 64)


def step(n: int, text: str) -> None:
    print(f"\n[{n}] {text}")


def ok(text: str) -> None:
    print(f"    OK  {text}")


def warn(text: str) -> None:
    print(f"    !!  {text}")


def ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        answer = input(f"    {prompt}{suffix}: ").strip()
    except EOFError:
        return default
    return answer or default


def ask_yes(prompt: str, default: bool = True) -> bool:
    hint = "Y/n" if default else "y/N"
    answer = ask(f"{prompt} ({hint})").lower()
    if not answer:
        return default
    return answer.startswith("y")


def ask_choice(prompt: str, count: int) -> int:
    """1〜count の番号を聞く。戻り値は 0 始まりの添字。"""
    while True:
        answer = ask(prompt, "1")
        if answer.isdigit() and 1 <= int(answer) <= count:
            return int(answer) - 1
        warn(t("w.err.number", n=count))


def _steam_paths() -> list[str]:
    roots: list[str] = []
    try:
        import winreg
        for hive, key in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        ):
            try:
                with winreg.OpenKey(hive, key) as k:
                    roots.append(winreg.QueryValueEx(k, "SteamPath")[0].replace("/", "\\"))
                    break
            except OSError:
                continue
    except ImportError:
        pass

    extra: list[str] = []
    for root in roots:
        vdf = os.path.join(root, "steamapps", "libraryfolders.vdf")
        if not os.path.exists(vdf):
            continue
        try:
            with open(vdf, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if '"path"' in line:
                        parts = line.split('"')
                        if len(parts) >= 4:
                            extra.append(parts[3].replace("\\\\", "\\"))
        except OSError:
            pass
    roots.extend(extra)

    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        roots.append(f"{letter}:\\SteamLibrary")
    return roots


def find_game() -> str | None:
    seen: set[str] = set()
    for root in _steam_paths():
        path = os.path.join(root, "steamapps", "common", "Deep Rock Galactic")
        if path in seen:
            continue
        seen.add(path)
        if os.path.exists(os.path.join(path, "FSD", "Binaries", "Win64", GAME_EXE)):
            return path
    return None


def resolve_game(preset: str | None = None) -> str | None:
    step(2, t("w.step.game"))
    path = preset or find_game()
    if path:
        ok(path)
        if ask_yes(t("w.game.use_this")):
            return path
        path = None

    while True:
        warn(t("w.game.not_found"))
        print(f"    {t('w.game.steam_hint')}")
        answer = ask(t("w.game.ask_path"))
        if not answer:
            return None
        answer = answer.strip('"')
        if os.path.exists(os.path.join(answer, "FSD", "Binaries", "Win64", GAME_EXE)):
            ok(answer)
            return answer
        warn(t("w.game.no_exe"))


def win64_dir(game: str) -> str:
    return os.path.join(game, "FSD", "Binaries", "Win64")


def ue4ss_dir(game: str) -> str | None:
    """UE4SS.dll のあるフォルダ。UE4SS が入っていなければ None。

    v4 は Win64\\ue4ss に、v3 は Win64 に入る。両方にあるときは ue4ss が使われる
    （v4 の dwmapi.dll が読む順）。設定ファイル・Mods・UE4SS.log もこのフォルダのもの。
    """
    base = win64_dir(game)
    for folder in (os.path.join(base, "ue4ss"), base):
        if os.path.exists(os.path.join(folder, "UE4SS.dll")):
            return folder
    return None


def find_ue4ss_item(game: str, name: str) -> str | None:
    """UE4SS が使っている name（設定ファイルや Mods）の場所。無ければ None。

    UE4SS と同じく、UE4SS.dll のあるフォルダを見て、無ければ Win64 を見る。
    UE4SS を先に消した人でも MOD の場所が分かるよう、DLL が無いときも新しい配置から見る。
    """
    base = win64_dir(game)
    for folder in (ue4ss_dir(game) or os.path.join(base, "ue4ss"), base):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            return path
    return None


def dll_version(path: str) -> tuple[int, int, int] | None:
    """DLL に埋め込まれている版。入っていなければ None。"""
    with open(path, "rb") as f:
        m = re.search(re.escape(DLL_VERSION_MARK) + rb"(.{8})", f.read(), re.S)
    if m is None:
        return None
    minor, major, _, patch = struct.unpack("<4H", m.group(1))
    return major, minor, patch


def ue4ss_outdated(game: str) -> bool:
    """入っている UE4SS が UE4SS_VERSION より古いか。入っていない・読めないときは False。

    UE4SS.dll に埋め込まれた版で決める。v3.0.1 以前には入っていないので、無ければ古いとみなす。
    v4.0.0 より後の開発版は 4.0.0 と書かれているので、新しいバージョンを古いバージョンに戻すことはない。
    """
    folder = ue4ss_dir(game)
    if folder is None:
        return False
    try:
        version = dll_version(os.path.join(folder, "UE4SS.dll"))
    except OSError:
        return False
    return version is None or version < tuple(int(n) for n in UE4SS_VERSION[1:].split("."))


def runtime_outdated(game: str) -> bool:
    """この PC の Visual C++ ランタイムでは、UE4SS_VERSION の UE4SS.dll を読み込めないか。

    ゲームが DLL を探すのと同じく、exe のあるフォルダ、System32 の順に見る。Sysnative は、
    32 ビットのプロセスから見た本物の System32。Windows でなければ分からないので False。
    """
    root = os.environ.get("SystemRoot")
    system = [os.path.join(root, name) for name in ("Sysnative", "System32")] if root else []
    for folder in (win64_dir(game), *system):
        with contextlib.suppress(OSError):
            version = dll_version(os.path.join(folder, RUNTIME_DLL))
            return version is None or version < RUNTIME_VERSION
    return bool(system)


def download_ue4ss() -> bytes:
    """UE4SS の配布 zip を取ってきて、SHA-256 を照合して返す。"""
    with urllib.request.urlopen(UE4SS_URL, timeout=60) as resp:
        data = resp.read()
    if hashlib.sha256(data).hexdigest() != UE4SS_SHA256:
        raise ValueError(t("w.ue4ss.checksum"))
    return data


def install_ue4ss(game: str) -> bool:
    step(3, t("w.step.ue4ss"))
    undo_ue4ss_update(game)
    target = win64_dir(game)
    folder = ue4ss_dir(game)
    # dwmapi.dll.new があれば、前に入れている途中で止まっている（extract_ue4ss を参照）
    if folder and not os.path.exists(os.path.join(target, "dwmapi.dll.new")):
        ok(t("w.ue4ss.found", path=os.path.join(folder, "UE4SS.dll")))
        update_ue4ss(game, lambda text: print(f"    {text}"), warn)
        harden_ue4ss(game)
        return True

    warn(t("w.ue4ss.missing"))
    if runtime_outdated(game):  # 入れると、ゲームが起動しなくなる（extract_ue4ss を参照）
        warn(t("w.ue4ss.runtime", new=UE4SS_VERSION, url=RUNTIME_URL))
        return False
    print(f"    {t('w.ue4ss.source', url=UE4SS_URL)}")
    print(f"    {t('w.ue4ss.downloading')}")
    try:
        data = download_ue4ss()
        print(f"    {t('w.ue4ss.extracting', kb=len(data) // 1024)}")
        extract_ue4ss(target, data)
    except Exception as exc:  # noqa: BLE001
        warn(t("w.failed", err=exc))
        print(f"    {t('w.ue4ss.manual')}")
        print(f"      {UE4SS_URL}")
        print(f"      {target}")
        return False

    ok(t("w.ue4ss.done", path=target))
    # DLL だけ消して入れ直した人など。前の配置の MOD は、黙って読まれなくなる
    unused = os.path.join(target, "Mods")
    left = other_mods(unused)
    if left:
        warn(t("w.ue4ss.old_mods", old=unused, names=", ".join(left), new=mods_dir(game)))
    harden_ue4ss(game)
    return True


def extract_ue4ss(target: str, data: bytes) -> None:
    """配布 zip を展開する。途中で失敗しても、ゲームは起動できるままにする。

    v4 の dwmapi.dll は、UE4SS.dll を読み込めないとゲームを終わらせる。だから最後に置く。
    UE4SS.dll はその直前。2つとも .new に書き終えてから、名前を変えて置く。どこで窓を閉じられても、
    UE4SS.dll が無いか dwmapi.dll.new が残っているので、次は入れ直しになる。
    """
    dlls = ("ue4ss/UE4SS.dll", "dwmapi.dll")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        skip = {n for n in UE4SS_USER_FILES if os.path.exists(os.path.join(target, n))}
        skip |= set(dlls)
        try:
            z.extractall(target, [n for n in z.namelist() if n not in skip])
            for name in dlls:
                with open(os.path.join(target, name + ".new"), "wb") as f:
                    f.write(z.read(name))
            for name in dlls:
                dll = os.path.join(target, name)
                os.replace(dll + ".new", dll)
                if not os.path.exists(dll):  # ウイルス対策ソフトがすぐに隔離することがある
                    raise FileNotFoundError(dll)
        except BaseException:
            # UE4SS.dll を残すと、次は導入済みとみなされ、dwmapi.dll が無いままになる
            for name in ("ue4ss/UE4SS.dll", *(name + ".new" for name in dlls)):
                with contextlib.suppress(OSError):
                    os.remove(os.path.join(target, name))
            raise


def update_ue4ss(game: str, info, alert) -> None:
    """入っている UE4SS が古ければ、聞かずに UE4SS_VERSION に入れ替える。

    セットアップと、ふだんの起動（drg_bridge.update_ue4ss）の両方から呼ぶ。info と alert は
    文言の出し先。MOD は前のバージョンでも動くので、できなかったときは知らせるだけで、今のまま続ける。
    """
    undo_ue4ss_update(game)
    if ue4ss_dir(game) is None:
        # ウイルス対策ソフトが消したものを、起動するたびに置き直すことはしない
        alert(t("w.ue4ss.gone"))
        return
    outdated = ue4ss_outdated(game)
    if runtime_outdated(game):
        problem = t("w.ue4ss.runtime", new=UE4SS_VERSION, url=RUNTIME_URL)
        alert(t("w.ue4ss.update_failed", new=UE4SS_VERSION, err=problem) if outdated else problem)
        return
    if not outdated:
        return
    info(t("w.ue4ss.updating", new=UE4SS_VERSION))
    try:
        replace_ue4ss_dll(game, download_ue4ss())
    except Exception as exc:  # noqa: BLE001
        alert(t("w.ue4ss.update_failed", new=UE4SS_VERSION, err=exc))
        return
    info(t("w.ue4ss.updated", new=UE4SS_VERSION))
    others = other_mods(mods_dir(game))
    if others:
        # C++ の MOD は UE4SS の版ごとに作り直しが要る。急に落ちるようになっても原因が分かるように
        alert(t("w.ue4ss.update_others", names=", ".join(others), new=UE4SS_VERSION))


def replace_ue4ss_dll(game: str, data: bytes) -> None:
    """UE4SS.dll だけを、置き場所は前のまま、zip の中のものに入れ替える。前のものは .bak に残す。

    zip をそのまま展開すると Win64\\ue4ss ができて、そちらの Mods と設定ファイルが使われ、
    Win64\\Mods に入れてある他の MOD が黙って読まれなくなる。dwmapi.dll は UE4SS.dll を読み込む
    だけなので、前のバージョンのままでよい（この更新のしかたは、公式のリリースノートで認められている）。
    """
    dll = os.path.join(ue4ss_dir(game), "UE4SS.dll")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        content = z.read("ue4ss/UE4SS.dll")
    try:
        with open(dll + ".new", "wb") as f:
            f.write(content)
        # 上書きではなく、名前を変えてから置く。ゲームの起動中（DLL を読み込み中）でもできる
        os.replace(dll, dll + ".bak")
        os.replace(dll + ".new", dll)
    except BaseException:
        # .new がウイルス対策ソフトに隔離されて消えていると、undo_ue4ss_update では戻らない
        with contextlib.suppress(OSError):
            if not os.path.exists(dll):
                os.replace(dll + ".bak", dll)
        undo_ue4ss_update(game)
        raise


def undo_ue4ss_update(game: str) -> None:
    """UE4SS.dll の入れ替えが途中で止まっていたら（.new が残っていたら）、前のものに戻す。

    失敗したときのほか、入れ替えている間に窓を閉じられた場合のために、次の起動でも呼ぶ。
    """
    for folder in (os.path.join(win64_dir(game), "ue4ss"), win64_dir(game)):
        dll = os.path.join(folder, "UE4SS.dll")
        with contextlib.suppress(OSError):
            if os.path.exists(dll + ".new"):
                if not os.path.exists(dll):
                    os.replace(dll + ".bak", dll)
                os.remove(dll + ".new")


UE4SS_SAFE_SETTINGS = {
    "bUseUObjectArrayCache": "false",
    "GuiConsoleEnabled": "0",
    "EnableDumping": "0",
}

UE4SS_SAMPLE_MODS = {
    "cheatmanagerenablermod",
    "actordumpermod",
    "consolecommandsmod",
    "consoleenablermod",
    "splitscreenmod",
    "linetracemod",
    "bpmodloadermod",
    "bpml_genericfunctions",
    "jsbluaprofilermod",
}


def write_text_atomic(path: str, text: str) -> None:
    """一時ファイルに書いてから置き換える。途中で止まっても元のファイルは壊れない。"""
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def harden_ue4ss(game: str) -> None:
    """UE4SS-settings.ini を安全側に倒す。"""
    path = find_ue4ss_item(game, "UE4SS-settings.ini")
    if path is None:
        return
    try:
        # v3.0.1 のファイルには BOM が付いている。install.ps1 と同じく、外して書く
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError as exc:  # noqa: BLE001
        warn(t("w.ue4ss.read_failed", err=exc))
        return

    changed = []
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in UE4SS_SAFE_SETTINGS:
            want = UE4SS_SAFE_SETTINGS[key]
            if line.split("=", 1)[1].strip() != want:
                lines[i] = f"{key} = {want}"
                changed.append(f"{key}={want}")

    if not changed:
        return
    try:
        write_text_atomic(path, "\n".join(lines) + "\n")
        ok(t("w.ue4ss.hardened", changed=", ".join(changed)))
    except OSError as exc:  # noqa: BLE001
        warn(t("w.ue4ss.write_failed", err=exc))


def existing_mods_dir(game: str) -> str | None:
    return find_ue4ss_item(game, "Mods")


def mods_dir(game: str) -> str:
    """UE4SS が MOD を読むフォルダ。無ければ作る。"""
    path = existing_mods_dir(game)
    if path is None:
        folder = ue4ss_dir(game) or os.path.join(win64_dir(game), "ue4ss")
        path = os.path.join(folder, "Mods")
        os.makedirs(path, exist_ok=True)
    return path


def other_mods(mods: str) -> list[str]:
    """mods の中の、利用者が自分で入れた MOD（UE4SS 同梱のものと DRGTranslate を除く）。"""
    ours = {MOD_NAME.lower(), f"{MOD_NAME}.bak".lower()}
    known = UE4SS_SAMPLE_MODS | {"shared", "keybinds"} | ours
    try:
        names = sorted(os.listdir(mods))
    except OSError:
        return []
    return [name for name in names
            if name.lower() not in known and os.path.isdir(os.path.join(mods, name))]


def installed_mod_version(game: str) -> str | None:
    """ゲームフォルダに入っている MOD の版（main.lua の MOD_VERSION）。読めなければ None。

    ゲームが読み込んでいる版とは限らない。UE4SS はゲームの起動時にしか Lua を読まないので、
    ゲームを起動したまま MOD を入れ替えると、ディスク上だけ新しいバージョンになる。
    """
    mods = existing_mods_dir(game)
    if not mods:
        return None
    try:
        with open(os.path.join(mods, MOD_NAME, "Scripts", "main.lua"),
                  encoding="utf-8", errors="replace") as f:
            m = re.search(r'^local MOD_VERSION = "([^"]*)"', f.read(), re.M)
    except OSError:
        return None
    return m.group(1) if m else None


def game_running() -> bool:
    """ゲームが動いているか。調べられなければ False（案内を出さないだけで済むので）。"""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {GAME_EXE}", "/NH"],
            capture_output=True, text=True, errors="replace", timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return GAME_EXE.lower() in (out or "").lower()


def park_backup(dest: str, backup: str) -> None:
    """既存の MOD を .bak に退避する（利用者が編集した config.lua を残すため）。

    UE4SS は enabled.txt のあるフォルダを MOD として読み込むので、そのままだと退避した
    ものが「DRGTranslate.bak」という2つ目の MOD として動き、フックが二重になる。
    enabled.txt を enabled.txt.off にして無効にしておく。
    """
    shutil.rmtree(backup, ignore_errors=True)
    shutil.move(dest, backup)
    flag = os.path.join(backup, "enabled.txt")
    if os.path.exists(flag):
        os.replace(flag, flag + ".off")


def restore_backup(dest: str, backup: str) -> None:
    """コピーに失敗したとき、退避しておいた MOD を元の場所と状態に戻す。"""
    if not os.path.isdir(backup):
        return
    shutil.rmtree(dest, ignore_errors=True)
    shutil.move(backup, dest)
    flag = os.path.join(dest, "enabled.txt")
    if os.path.exists(flag + ".off"):
        os.replace(flag + ".off", flag)


def replace_mod(game: str, mod_source: str) -> tuple[str, bool]:
    """同梱の MOD をゲームフォルダにコピーする。(コピー先, 前の MOD を退避したか) を返す。

    前の MOD は .bak に退避する。コピーに失敗したら元に戻してから OSError を投げる。
    """
    mods = mods_dir(game)
    dest = os.path.join(mods, MOD_NAME)
    backup = os.path.join(mods, f"{MOD_NAME}.bak")
    parked = False
    try:
        if os.path.exists(dest):
            park_backup(dest, backup)
            parked = True
        shutil.copytree(mod_source, dest)
    except OSError:
        if parked:
            try:
                restore_backup(dest, backup)
            except OSError:
                pass
        raise
    return dest, parked


def install_mod(game: str, mod_source: str) -> bool:
    step(4, t("w.step.mod"))
    if not os.path.isdir(mod_source):
        warn(t("w.mod.source_missing", path=mod_source))
        return False

    mods = mods_dir(game)
    try:
        dest, parked = replace_mod(game, mod_source)
    except OSError as exc:
        warn(t("w.mod.copy_failed", err=exc))
        print(f"    {t('w.mod.close_game')}")
        return False
    if parked:
        print(f"    {t('w.mod.backup', name=MOD_NAME)}")
    ok(dest)
    if game_running():
        # UE4SS は起動時にしか Lua を読まないので、今動いているゲームには古い MOD が残っている
        warn(t("w.mod.restart_game"))

    mods_txt = os.path.join(mods, "mods.txt")
    lines: list[str] = []
    if os.path.exists(mods_txt):
        try:
            with open(mods_txt, encoding="utf-8-sig", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            lines = []
    entry = f"{MOD_NAME} : 1"
    replaced = False
    disabled = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith(";") or ":" not in stripped:
            continue
        name = stripped.split(":", 1)[0].strip()
        if name.lower() == MOD_NAME.lower():
            lines[i] = entry
            replaced = True
        elif name.lower() in UE4SS_SAMPLE_MODS:
            if stripped.split(":", 1)[1].strip() != "0":
                lines[i] = f"{name} : 0"
                disabled.append(name)
    if not replaced:
        lines.append(entry)
    try:
        # 利用者が入れている他の MOD の一覧でもあるので、書き換える前に控えを取る
        if os.path.exists(mods_txt):
            shutil.copyfile(mods_txt, mods_txt + ".bak")
        write_text_atomic(mods_txt, "\n".join(lines) + "\n")
        ok(t("w.mod.registered", entry=entry))
        if disabled:
            ok(t("w.mod.samples_off", names=", ".join(disabled)))
    except OSError as exc:
        warn(t("w.mod.modstxt_failed", err=exc))
        return False
    return True


# 言語を選ぶと決まる設定。write_env() は渡した項目だけを書き換えるので、ここに挙げた
# 項目は言語によらず必ず全部返すこと。1つでも条件つきで省くと、セットアップを別の言語で
# やり直したときに前の言語の値が残る（b0a2ea7 の不具合）。test_wizard_rerun.py で縛っている
LANGUAGE_SETTING_KEYS = (
    "DRGT_UI_LANG",
    "DRGT_INCOMING_TARGET",
    "DRGT_INCOMING_FORMAT",
    "DRGT_OUTGOING_SOURCE",
    "DRGT_OUTGOING_TARGETS",
    "DRGT_RELAY_TARGETS",
    "DRGT_RELAY_MAX_LANGS",
    "DRGT_INCOMING_SKIP_LANGUAGES",
)


def language_settings(lang: str) -> dict[str, str | None]:
    """自分の言語から、言語まわりの設定をまとめて作る（LANGUAGE_SETTING_KEYS を全部）。

    値が None の項目は、書かずにコメントへ戻す（＝既定に戻す）。書かなければほかの設定に
    追従する項目（中継の上限は中継先の数、訳さない言語は受信の訳す先）を固定の値で
    書いてしまうと、あとで settings.ini の言語を直したときに追従しなくなるため。
    """
    others = [x for x in BASE_LANGUAGES if x != lang]
    relay = [lang] + others
    base = lang.split("-")[0]
    values: dict[str, str | None] = {
        "DRGT_UI_LANG": lang,
        "DRGT_INCOMING_TARGET": lang,
        "DRGT_INCOMING_FORMAT": INCOMING_LABELS.get(lang, "[TL]") + " {sender}: {text}",
        "DRGT_OUTGOING_SOURCE": lang,
        "DRGT_OUTGOING_TARGETS": ",".join(others),
        "DRGT_RELAY_TARGETS": ",".join(relay),
        "DRGT_RELAY_MAX_LANGS": None,
        # 言語判定は文字の種類で見るので zh-tw のような地域つきの言語は
        # 元の言語（zh）までしか分からない。そのときだけ書く
        "DRGT_INCOMING_SKIP_LANGUAGES": base if base != lang else None,
    }
    return values


def choose_language() -> str:
    """最初の質問。ここから先の案内は選ばれた言語で出す。

    まだ言語が分からない時点の問いかけなので、この節だけ日本語と英語を併記する。
    書き込みは save_language で、APIキーが入ったあとに行う。
    """
    step(1, "言語を選んでください / Choose your language")
    print("      この画面の案内と、他の人の発言の訳がこの言語になります。")
    print("      These questions and the chat you read are shown in this language.")
    for i, (code, label) in enumerate(LANGUAGES, 1):
        print(f"      {i}) {label} ({code})")

    index = ask_choice("番号 / number", len(LANGUAGES))
    lang, label = LANGUAGES[index]
    i18n.set_lang(lang)

    values = language_settings(lang)
    ok(t("w.lang.ok", label=label, lang=lang, targets=values["DRGT_OUTGOING_TARGETS"]))
    print(f"      {t('w.lang.note')}")
    return lang


def save_language(env_path: str, example_path: str, lang: str) -> None:
    """選んだ言語を設定ファイルへ書く。APIキーが入ったあとに呼ぶ。"""
    values = language_settings(lang)
    ensure_env_file(env_path, example_path)
    write_env(env_path, values)
    os.environ.update({k: v for k, v in values.items() if v is not None})


def choose_provider() -> tuple[str, str, str, str]:
    step(5, t("w.step.provider"))
    for i, (_, label, _, _, note_key) in enumerate(PROVIDERS, 1):
        print(f"      {i}) {label:<8} {t(note_key)}")
    key, label, env, url, _ = PROVIDERS[ask_choice(t("w.prompt.number"), len(PROVIDERS))]
    return key, label, env, url


def ensure_env_file(env_path: str, example_path: str) -> None:
    """設定ファイルが無ければ見本から作る。全項目の説明を残したいので上書きはしない。"""
    if not os.path.exists(env_path) and os.path.exists(example_path):
        shutil.copyfile(example_path, env_path)


def _active_key(line: str) -> str | None:
    """コメントでない `KEY=value` の行なら KEY を返す（load_dotenv と同じ読み方）。"""
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    if stripped.lower().startswith("export "):
        stripped = stripped[7:].lstrip()
    name, sep, _ = stripped.partition("=")
    return name.strip() if sep else None


def write_env(env_path: str, values: dict[str, str | None]) -> None:
    """既存の設定ファイルを壊さずに、渡された項目だけ書き換える。

    値が None の項目は、書かれている行をコメントに戻す（既定に戻す）。
    """
    lines: list[str] = []
    if os.path.exists(env_path):
        with open(env_path, encoding="utf-8") as f:
            lines = f.read().splitlines()

    def upsert(key: str, value: str) -> None:
        target = f"{key}={value}"
        for i, line in enumerate(lines):
            stripped = line.lstrip("#").strip()
            if stripped.split("=")[0].strip() == key:
                lines[i] = target
                return
        lines.append(target)

    def reset(key: str) -> None:
        for i, line in enumerate(lines):
            if _active_key(line) == key:
                lines[i] = "#" + line.strip()

    for key, value in values.items():
        if value is None:
            reset(key)
        else:
            upsert(key, value)

    write_text_atomic(env_path, "\n".join(lines) + "\n")


def read_env_value(env_path: str, key: str) -> str:
    """設定ファイルに書いてある値を読む。コメント行は見ない。無ければ空文字。"""
    if not os.path.exists(env_path):
        return ""
    with open(env_path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.lower().startswith("export "):
                line = line[7:].lstrip()
            name, sep, value = line.partition("=")
            if sep and name.strip() == key:
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                return value
    return ""


def configure(env_path: str, example_path: str) -> tuple[str, str] | None:
    provider, label, env_name, url = choose_provider()

    print(f"\n    {t('w.key.need', label=label)}")
    print(f"      {t('w.key.where', url=url)}")
    if provider in ("openai", "claude"):
        pkg = "openai" if provider == "openai" else "anthropic"
        print(f"      {t('w.key.bundled', pkg=pkg)}")

    # OS の環境変数に加え、やり直しのときは settings.ini に保存済みのキーも使い回せる
    # （ウィザードは settings.ini を読み込む前に動くので、ここで直接読む）
    existing = (os.environ.get(env_name, "") or read_env_value(env_path, env_name)).strip()
    reuse = False
    if existing:
        masked = existing[:6] + "..." + existing[-4:] if len(existing) > 12 else "***"
        print(f"    {t('w.key.existing', masked=masked)}")
        reuse = not ask_yes(t("w.key.reenter"), default=False)

    values = {"DRGT_PROVIDER": provider}
    if not reuse:
        # 入力を空欄で終えたら、設定ファイルを作らずに中止する。
        # ここから下の書き込みには進まないこと
        while True:
            api_key = ask(t("w.key.ask"))
            if not api_key:
                return None
            if len(api_key) < 8:
                warn(t("w.key.short"))
                continue
            break
        values[env_name] = api_key
        os.environ[env_name] = api_key

    ensure_env_file(env_path, example_path)
    write_env(env_path, values)
    os.environ["DRGT_PROVIDER"] = provider
    ok(t("w.saved", path=env_path))
    return provider, env_name


def verify(build_bridge, lang: str = "ja") -> bool:
    step(6, t("w.step.verify"))
    sample = ("気をつけろ、大群が来るぞ" if lang.startswith("en")
              else "watch out, swarm incoming")
    try:
        bridge = build_bridge()
        problem = bridge.translator.provider.setup_problem()
        if problem:
            warn(t("w.verify.missing"))
            for line in problem.splitlines():
                print(f"      {line}")
            return False
        translated, _ = bridge.translator.translate(sample, None, lang)
    except Exception as exc:  # noqa: BLE001
        warn(t("w.failed", err=exc))
        print(f"    {t('w.verify.check')}")
        return False

    print(f"      {sample}")
    print(f"        → {translated}")
    ok(t("w.verify.ok"))
    return True


def run(*, env_path: str, example_path: str, mod_source: str, build_bridge,
        game_path: str | None = None) -> bool:
    """セットアップを最後まで通す。成功したら True。"""
    title("DRGTranslate")
    lang = choose_language()

    title(t("w.title"))
    print(f"  {t('w.intro')}")
    print(f"  {t('w.intro.cancel')}")

    game = resolve_game(game_path)
    if not game:
        return False
    if not install_ue4ss(game):
        return False
    if not install_mod(game, mod_source):
        return False
    if not configure(env_path, example_path):
        return False
    save_language(env_path, example_path, lang)
    if not verify(build_bridge, lang):
        warn(t("w.verify.saved_anyway"))
        print(f"    {t('w.verify.fix_restart', path=env_path)}")
        return False

    title(t("w.done.title"))
    print(f"  {t('w.done.starting')}")
    print(f"  {t('w.done.keep_open')}")
    print()
    ini = os.path.basename(env_path)
    print(f"  {t('w.done.game_lang', lang=i18n.label(lang))}")
    print(f"  {t('w.done.f9')}")
    print(f"  {t('w.done.settings', ini=ini)}")
    print(f"  {t('w.done.redo', ini=ini)}")
    print(f"  {t('w.done.readme', readme=i18n.readme(lang))}")
    print()
    return True
