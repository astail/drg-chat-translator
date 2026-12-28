"""bridge のテストで共通に使う fixture。

- fake_cfg     … 既定の設定からキャッシュを切ったもの（テストの中で書き換えてよい）
- make_bridge  … --fake の Bridge を作る。スレッドと通信フォルダのロックも後始末する
- bridge       … make_bridge() で作った既定の Bridge
- read_out     … to_game.txt（bridge → MOD）に書かれた行を読む
- clean_env    … 設定に関わる環境変数を消し、渡した値だけを入れる
- no_real_game … （自動）実機のゲームフォルダを見つけない。MOD を書き換えないように
- empty_game   … UE4SS も MOD も入っていないゲームフォルダ
- win64        … empty_game の FSD/Binaries/Win64
- make_ue4ss_zip … 偽物の UE4SS の zip を作る（既定は v4 の配布 zip と同じ配置）。fake_dll は中の DLL
- serve_ue4ss  … UE4SS のダウンロードを、その zip に差し替える
- system32     … この PC の System32 の代わりの、空のフォルダ（Linux でも Windows のつもりで動く）
- install_ps1  … install.ps1 を Windows PowerShell で動かす
- isolated     … main() を走らせても、環境変数・表示言語・ログの設定をほかのテストに残さない
"""

from __future__ import annotations

import copy
import hashlib
import io
import logging
import os
import shutil
import struct
import subprocess
import time
import zipfile
from pathlib import Path

import pytest

import drg_bridge
import i18n
import setup_wizard
from drg_bridge import DEFAULTS, Bridge, decode_line

ROOT = Path(__file__).resolve().parent.parent

# 設定に関わる環境変数（利用者の環境や settings.ini の値がテストに混ざらないように消す）
CONFIG_ENV = ("DRGT_",) + drg_bridge.SECRET_ENV_NAMES


@pytest.fixture(autouse=True)
def no_real_game(monkeypatch) -> None:
    monkeypatch.setattr(setup_wizard, "find_game", lambda: None)


@pytest.fixture
def empty_game(tmp_path) -> str:
    game = str(tmp_path / "Deep Rock Galactic")
    win64 = Path(setup_wizard.win64_dir(game))
    win64.mkdir(parents=True)
    (win64 / setup_wizard.GAME_EXE).write_bytes(b"")
    return game


@pytest.fixture
def win64(empty_game) -> Path:
    return Path(setup_wizard.win64_dir(empty_game))


def fake_dll(name: str, major: int, minor: int, patch: int) -> bytes:
    """版の情報（VS_FIXEDFILEINFO）だけが、本物の DLL と同じ形で入っているファイル。"""
    return (name.encode() + b"\xbd\x04\xef\xfe\x00\x00\x01\x00"
            + struct.pack("<4H", minor, major, 0, patch) + b"rest")


# UE4SS v4 の配布 zip と同じ配置。中身は、どこから来たか見分けがつけばよい
UE4SS_V4_FILES = {
    "dwmapi.dll": b"v4 dwmapi",
    "ue4ss/UE4SS.dll": fake_dll("v4 UE4SS", 4, 0, 0),
    "ue4ss/UE4SS-settings.ini": b"[Debug]\nGuiConsoleEnabled = 1\nEnableDumping = 1\n",
    "ue4ss/Mods/mods.txt": b"ConsoleEnablerMod : 1\n\n; Built-in keybinds\nKeybinds : 1\n",
    "ue4ss/Mods/ConsoleEnablerMod/Scripts/main.lua": b"",
    "ue4ss/Mods/Keybinds/Scripts/main.lua": b"",
}


@pytest.fixture
def make_ue4ss_zip():
    def make(files: dict[str, bytes] = UE4SS_V4_FILES) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, content in files.items():
                z.writestr(name, content)
        return buf.getvalue()

    return make


@pytest.fixture
def serve_ue4ss(make_ue4ss_zip, monkeypatch):
    def serve(files: dict[str, bytes] = UE4SS_V4_FILES, trusted: bool = True) -> list[str]:
        """trusted=False なら SHA-256 が合わない zip になる。取りにきた URL が溜まるリストを返す。"""
        data = make_ue4ss_zip(files)
        urls: list[str] = []

        def urlopen(url, *args, **kwargs):
            urls.append(url)
            return io.BytesIO(data)

        monkeypatch.setattr(setup_wizard.urllib.request, "urlopen", urlopen)
        if trusted:
            monkeypatch.setattr(setup_wizard, "UE4SS_SHA256", hashlib.sha256(data).hexdigest())
        return urls

    return serve


# Steam がゲームと一緒に入れる Visual C++ ランタイム。UE4SS v4 には古すぎる
OLD_RUNTIME = fake_dll("runtime", 14, 28, 29334)


@pytest.fixture
def system32(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "Windows" / "System32"
    folder.mkdir(parents=True)
    monkeypatch.setenv("SystemRoot", str(folder.parent))
    return folder


@pytest.fixture
def install_ps1(tmp_path):
    """run(ゲームフォルダ, *引数) で動かし、(終了コード, 出力) を返す。

    settings.ini はスクリプトと同じフォルダに作られるので、一式をコピーして動かす。
    edit でスクリプトの中身を書き換え、before で先に走らせる PowerShell を足せる。
    """
    src, temp = tmp_path / "src", tmp_path / "temp"
    shutil.copytree(ROOT / "mod", src / "mod")
    shutil.copy(ROOT / "settings.example.ini", src)
    temp.mkdir()
    # CI の既定のシェル（PowerShell 7）の PSModulePath を引き継ぐと、Windows PowerShell が
    # 7 用のモジュールを読もうとして Get-FileHash などが使えなくなる
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    env |= {"APPDATA": str(tmp_path / "appdata"), "TEMP": str(temp), "TMP": str(temp)}

    def run(game: str, *args: str, edit=lambda script: script, before: str = "") -> tuple[int, str]:
        script = edit((ROOT / "install.ps1").read_text(encoding="utf-8-sig"))
        (src / "install.ps1").write_text(script, encoding="utf-8-sig")
        command = (f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; {before}; "
                   f"& '{src / 'install.ps1'}' -GamePath '{game}' {' '.join(args)}; "
                   "exit $LASTEXITCODE")
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, env=env)
        return done.returncode, done.stdout + done.stderr

    return run


@pytest.fixture
def fake_cfg() -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    cfg["cache"]["enabled"] = False
    return cfg


@pytest.fixture
def make_bridge(tmp_path, fake_cfg):
    made: list[Bridge] = []

    def make(cfg: dict | None = None, directory=None, **kwargs) -> Bridge:
        b = Bridge(fake_cfg if cfg is None else cfg, str(directory or tmp_path),
                   fake=True, **kwargs)
        made.append(b)
        return b

    yield make
    for b in made:
        b.stop()
        b.pool.shutdown(wait=True)
        b.overlay_pool.shutdown(wait=True)
        if b.ipc is not None:
            b.ipc.cleanup()


@pytest.fixture
def bridge(make_bridge) -> Bridge:
    return make_bridge()


@pytest.fixture
def read_out():
    def read(b: Bridge, timeout: float = 0.0) -> list[list[str]]:
        """to_game.txt の行。timeout を渡すと、何か書かれるまで最大その秒数だけ待つ。"""
        deadline = time.monotonic() + timeout
        while True:
            with open(b.ipc.p_out, encoding="utf-8") as f:
                rows = [decode_line(line.rstrip("\n")) for line in f if line.strip()]
            if rows or time.monotonic() >= deadline:
                return rows
            time.sleep(0.05)

    return read


@pytest.fixture
def clean_env(monkeypatch):
    def set_env(**values: str) -> None:
        for key in [k for k in os.environ if k.startswith(CONFIG_ENV)]:
            monkeypatch.delenv(key, raising=False)
        for key, value in values.items():
            monkeypatch.setenv(key, value)

    set_env()
    return set_env


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """main() は settings.ini を os.environ に読み込み、表示言語とログの設定を変える。

    環境変数は丸ごと差し替え、表示言語とログのハンドラ・レベルはテストのあとに戻す。
    """
    clean = {k: v for k, v in os.environ.items() if not k.startswith(CONFIG_ENV)}
    monkeypatch.setattr(os, "environ", clean)
    monkeypatch.setattr(i18n, "_lang", i18n._lang)
    yield tmp_path
    close_log_handlers()


def close_log_handlers() -> None:
    """setup_logging が付けたハンドラを閉じて外す（開いたままだと Windows でファイルを消せない）。"""
    root = logging.getLogger()
    for h in list(root.handlers):
        h.close()
        root.removeHandler(h)
    drg_bridge.log.setLevel(logging.NOTSET)
