"""UE4SS の新旧どちらの配置でも、設定と MOD が「UE4SS が読む場所」に入ることのテスト。

v4 は Win64\\ue4ss の下に、v3 は Win64 の直下に、UE4SS.dll・設定・Mods を置く。
場所を取り違えると、MOD が読み込まれなかったり、安全側の設定が効かなかったりする。

リポジトリルートから `python3 -m pytest bridge/test_ue4ss_layout.py` で実行する。
"""

from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

import pytest

import setup_wizard
from conftest import UE4SS_V4_FILES
from setup_wizard import MOD_NAME, find_ue4ss_item, install_mod, install_ue4ss, mods_dir, ue4ss_dir

SETTINGS = "UE4SS-settings.ini"
UNSAFE = "[Debug]\nGuiConsoleEnabled = 1\nEnableDumping = 1\n"


def put(root: Path, *names: str, text: str = "") -> None:
    """ファイルを作る。/ で終わる名前はフォルダ。"""
    for name in names:
        path = root / name
        if name.endswith("/"):
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")


@pytest.fixture
def mod_source(tmp_path) -> str:
    put(tmp_path / "source" / MOD_NAME, "enabled.txt", "Scripts/main.lua", text="-- new\n")
    return str(tmp_path / "source" / MOD_NAME)


@pytest.mark.parametrize("files, folder", [
    (["ue4ss/UE4SS.dll"], "ue4ss"),
    (["UE4SS.dll"], ""),
    # 両方にあるときは、v4 の dwmapi.dll が ue4ss のほうを読む
    (["UE4SS.dll", "ue4ss/UE4SS.dll"], "ue4ss"),
])
def test_settings_and_mods_are_next_to_the_dll(empty_game, win64, files, folder) -> None:
    put(win64, *files)
    put(win64, "Mods/", "ue4ss/Mods/", SETTINGS, f"ue4ss/{SETTINGS}")
    assert Path(ue4ss_dir(empty_game)) == win64 / folder
    assert Path(find_ue4ss_item(empty_game, "Mods")) == win64 / folder / "Mods"
    assert Path(find_ue4ss_item(empty_game, SETTINGS)) == win64 / folder / SETTINGS


def test_new_layout_falls_back_to_win64_like_ue4ss(empty_game, win64) -> None:
    """v4 は、ue4ss に無い設定と Mods を Win64 から読む（v3 から DLL だけ移した人）。同じ場所を見ること。"""
    put(win64, "ue4ss/UE4SS.dll", "Mods/", SETTINGS)
    assert Path(mods_dir(empty_game)) == win64 / "Mods"
    assert Path(find_ue4ss_item(empty_game, SETTINGS)) == win64 / SETTINGS
    assert not (win64 / "ue4ss" / "Mods").exists()


def test_old_layout_never_looks_into_ue4ss(empty_game, win64) -> None:
    """v3 は ue4ss フォルダを読まない。新しい配置の残りがあっても、そちらに MOD を入れないこと。"""
    put(win64, "UE4SS.dll", "ue4ss/Mods/")
    assert Path(mods_dir(empty_game)) == win64 / "Mods"
    assert (win64 / "Mods").is_dir()


@pytest.mark.parametrize("left, found", [
    (["ue4ss/Mods/"], "ue4ss/Mods"),
    (["Mods/"], "Mods"),
    ([], None),
])
def test_mods_are_found_after_ue4ss_was_removed(empty_game, win64, left, found) -> None:
    """UE4SS.dll を先に消した人でも、入っている MOD の場所と版が分かること。"""
    put(win64, *left)
    path = find_ue4ss_item(empty_game, "Mods")
    assert (path and Path(path)) == (found and win64 / found)
    assert ue4ss_dir(empty_game) is None


@pytest.mark.parametrize("dll, created", [
    ("ue4ss/UE4SS.dll", "ue4ss/Mods"),
    ("UE4SS.dll", "Mods"),
    (None, "ue4ss/Mods"),
])
def test_missing_mods_folder_is_created_where_ue4ss_reads(empty_game, win64, dll, created) -> None:
    if dll:
        put(win64, dll)
    assert Path(mods_dir(empty_game)) == win64 / created
    assert (win64 / created).is_dir()


@pytest.mark.parametrize("folder", ["ue4ss", ""])
def test_hardens_the_settings_that_are_used(empty_game, win64, folder) -> None:
    """安全側の設定は、使われているほうの UE4SS-settings.ini に書くこと。"""
    put(win64 / folder, "UE4SS.dll")
    put(win64, SETTINGS, f"ue4ss/{SETTINGS}", text=UNSAFE)
    setup_wizard.harden_ue4ss(empty_game)
    other = "" if folder else "ue4ss"
    assert (win64 / folder / SETTINGS).read_text(encoding="utf-8") == (
        "[Debug]\nGuiConsoleEnabled = 0\nEnableDumping = 0\n")
    assert (win64 / other / SETTINGS).read_text(encoding="utf-8") == UNSAFE


def test_fresh_install(empty_game, win64, mod_source, serve_ue4ss, capsys) -> None:
    """何も無いところから入れると、聞かれずに、すべて ue4ss の下にそろうこと。"""
    serve_ue4ss()
    assert install_ue4ss(empty_game) is True
    assert install_mod(empty_game, mod_source) is True

    assert sorted(p.name for p in win64.iterdir()) == [
        "FSD-Win64-Shipping.exe", "dwmapi.dll", "ue4ss"]
    mods = win64 / "ue4ss" / "Mods"
    assert (mods / MOD_NAME / "Scripts" / "main.lua").read_text(encoding="utf-8") == "-- new\n"
    assert (mods / "mods.txt").read_text(encoding="utf-8").splitlines() == [
        "ConsoleEnablerMod : 0", "", "; Built-in keybinds", "Keybinds : 1", f"{MOD_NAME} : 1"]
    assert "EnableDumping = 0" in (win64 / "ue4ss" / SETTINGS).read_text(encoding="utf-8")
    assert "!!" not in capsys.readouterr().out.split(setup_wizard.UE4SS_URL)[1]  # 注意は出ない


def test_reinstall_keeps_what_the_user_edited(empty_game, win64, serve_ue4ss) -> None:
    """UE4SS.dll だけ無くなって入れ直すときに、ほかの MOD の登録と、変えた設定を消さないこと。"""
    put(win64, "ue4ss/Mods/mods.txt", text="BetterHud : 1\n")
    put(win64, f"ue4ss/{SETTINGS}", text="[General]\nEnableHotReloadSystem = 1\n")
    serve_ue4ss()
    assert install_ue4ss(empty_game) is True
    assert (win64 / "ue4ss/Mods/mods.txt").read_text(encoding="utf-8") == "BetterHud : 1\n"
    assert "EnableHotReloadSystem = 1" in (win64 / "ue4ss" / SETTINGS).read_text(encoding="utf-8")
    assert (win64 / "ue4ss/UE4SS.dll").read_bytes() == UE4SS_V4_FILES["ue4ss/UE4SS.dll"]


@pytest.mark.parametrize("module, name, stuck", [
    (shutil, "copyfileobj", "UE4SS.dll"),  # 容量が足りない・ウイルス対策ソフトに止められた
    (os, "replace", "dwmapi.dll"),  # ゲームが読み込んでいる
])
def test_failed_install_does_not_stop_the_game(empty_game, win64, serve_ue4ss, monkeypatch,
                                               module, name, stuck) -> None:
    """展開の途中で失敗しても、ゲームは起動でき、もう一度やればそろうこと。

    v4 の dwmapi.dll は、UE4SS.dll を読み込めないとゲームを終わらせる。逆に UE4SS.dll だけ残すと、
    次は導入済みとみなされて、dwmapi.dll が無いままになる。
    """
    real = getattr(module, name)

    def flaky(src, dst):
        if os.path.basename(getattr(dst, "name", dst)) == stuck:
            raise OSError("cannot write")
        real(src, dst)

    serve_ue4ss()
    with monkeypatch.context() as m:
        m.setattr(module, name, flaky)
        assert install_ue4ss(empty_game) is False
    assert list(win64.rglob("*.dll")) == []

    assert install_ue4ss(empty_game) is True
    assert (win64 / "dwmapi.dll").is_file() and (win64 / "ue4ss/UE4SS.dll").is_file()


def on_extract(monkeypatch, action) -> None:
    """zip から1つ取り出すたびに action(取り出したファイルのパス) を呼ぶ。"""
    real = zipfile.ZipFile._extract_member

    def extract(self, *args):
        path = real(self, *args)
        action(Path(path))
        return path

    monkeypatch.setattr(zipfile.ZipFile, "_extract_member", extract)


def test_quarantined_dll_does_not_stop_the_game(empty_game, win64, serve_ue4ss,
                                                monkeypatch) -> None:
    """展開した UE4SS.dll をウイルス対策ソフトがすぐ消したら、dwmapi.dll を置かないこと。"""
    serve_ue4ss()
    on_extract(monkeypatch, lambda path: path.unlink() if path.name == "UE4SS.dll" else None)
    assert install_ue4ss(empty_game) is False
    assert not (win64 / "dwmapi.dll").exists()


@pytest.mark.parametrize("last", [SETTINGS, "mods.txt"])
def test_killed_fresh_install_is_finished_next_time(empty_game, win64, serve_ue4ss, monkeypatch,
                                                    last) -> None:
    """展開の途中で窓を閉じられても（後片付けも走らない）、次で dwmapi.dll までそろうこと。"""
    class Killed(BaseException):
        pass

    def stop(path):
        if not isinstance(path, Path) or path.name == last:
            raise Killed

    serve_ue4ss()
    with monkeypatch.context() as m:
        on_extract(m, stop)
        m.setattr(os, "remove", stop)
        with pytest.raises(Killed):
            install_ue4ss(empty_game)
    assert install_ue4ss(empty_game) is True
    assert (win64 / "dwmapi.dll").is_file() and (win64 / "ue4ss/UE4SS.dll").is_file()


def test_fresh_install_tells_about_mods_that_are_no_longer_loaded(
        empty_game, win64, serve_ue4ss, capsys) -> None:
    """v3 の DLL だけ消して入れ直すと、前の配置の MOD は読まれなくなる。利用者の MOD だけを挙げること。"""
    put(win64, "Mods/BetterHud/Scripts/main.lua", "Mods/Keybinds/Scripts/main.lua",
        "Mods/ConsoleEnablerMod/Scripts/main.lua", f"Mods/{MOD_NAME}/Scripts/main.lua",
        "Mods/shared/UEHelpers/UEHelpers.lua", "Mods/mods.txt")
    serve_ue4ss()
    assert install_ue4ss(empty_game) is True
    warning = [line for line in capsys.readouterr().out.splitlines() if "BetterHud" in line]
    assert len(warning) == 1
    assert "(BetterHud)" in warning[0] or "（BetterHud）" in warning[0]
    assert str(win64 / "Mods") in warning[0] and str(win64 / "ue4ss" / "Mods") in warning[0]
