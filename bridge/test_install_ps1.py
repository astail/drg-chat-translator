"""install.ps1 を Windows PowerShell で実際に動かすテスト（Windows だけで走る）。

exe のウィザード（setup_wizard.py）と同じことをするスクリプトなので、同じ状態のゲームフォルダに
両方を動かして、結果が1バイトも違わないことを確かめる。

リポジトリルートから `python3 -m pytest bridge/test_install_ps1.py` で実行する。
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import struct
import sys
from pathlib import Path

import pytest

import setup_wizard
from conftest import UE4SS_V4_FILES

if os.name != "nt":
    pytest.skip("install.ps1 は Windows PowerShell で動く", allow_module_level=True)

ROOT = Path(__file__).resolve().parent.parent


PYTHON_DLL = (Path(sys.base_prefix) / "python3.dll").read_bytes()


def real_dll(major: int, minor: int, patch: int) -> bytes:
    """本物の DLL の、版だけを書き換えたもの。PowerShell は本物の DLL からしか版を読めない。"""
    data = PYTHON_DLL
    at = data.index(setup_wizard.DLL_VERSION_MARK) + len(setup_wizard.DLL_VERSION_MARK)
    return data[:at] + struct.pack("<4H", minor, major, 0, patch) + data[at + 8:]


V4_ZIP = {**UE4SS_V4_FILES, "ue4ss/UE4SS.dll": real_dll(4, 0, 0)}
OLD = {
    "UE4SS.dll": b"v3 UE4SS",  # v3.0.1 以前の DLL には、版の情報が入っていない
    "dwmapi.dll": b"v3 dwmapi",
    "UE4SS-settings.ini": b"\xef\xbb\xbf[Debug]\nGuiConsoleEnabled = 1\nEnableDumping = 1\n",
    "Mods/mods.txt": b"ConsoleEnablerMod : 1\nBetterHud : 1\nDRGTranslate : 0\n",
    "Mods/BetterHud/Scripts/main.lua": b"-- user mod\n",
    "Mods/DRGTranslate/enabled.txt": b"",
    "Mods/DRGTranslate/Scripts/config.lua": b"-- edited by user\n",
}
NEW = {f"ue4ss/{name}": content for name, content in OLD.items() if name != "dwmapi.dll"}
NEW |= {"dwmapi.dll": b"v4 dwmapi", "ue4ss/UE4SS.dll": real_dll(4, 0, 0)}


def put(root: Path, files: dict[str, bytes]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def install(tmp_path, empty_game, install_ps1, make_ue4ss_zip):
    """install(*引数) で empty_game に対して動かし、(終了コード, 出力) を返す。

    ダウンロードは偽物の zip に差し替え、照合する SHA-256 も偽物のものにする。
    """
    zip_path = tmp_path / "ue4ss.zip"

    def run(*args: str, files: dict[str, bytes] = V4_ZIP, trusted: bool = True):
        data = make_ue4ss_zip(files)
        zip_path.write_bytes(data)

        def edit(script: str) -> str:
            digest = hashlib.sha256(data).hexdigest()
            return script.replace(setup_wizard.UE4SS_SHA256, digest) if trusted else script

        download = ("function Invoke-WebRequest { param($Uri, $OutFile, [switch]$UseBasicParsing) "
                    f"Copy-Item '{zip_path}' $OutFile }}")
        return install_ps1(empty_game, *args, edit=edit, before=download)

    return run


@contextlib.contextmanager
def loaded(dll: Path):
    """ゲームが DLL を読み込んでいる間と同じ状態（上書きも削除もできない）にする。"""
    import _ctypes

    handle = _ctypes.LoadLibrary(str(dll))
    try:
        yield
    finally:
        _ctypes.FreeLibrary(handle)


def without(files: dict[str, bytes], *names: str) -> dict[str, bytes]:
    return {name: content for name, content in files.items() if name not in names}


@pytest.mark.parametrize("before, args, zip_files, trusted, downloads", [
    pytest.param({}, [], V4_ZIP, True, True, id="fresh"),
    pytest.param({}, ["-InstallUE4SS"], V4_ZIP, True, True, id="fresh-old-command"),
    pytest.param(OLD, [], V4_ZIP, True, True, id="update"),
    pytest.param({**OLD, "UE4SS.dll.bak": b"older"}, [], V4_ZIP, True, True, id="update-again"),
    pytest.param({**NEW, "ue4ss/UE4SS.dll": real_dll(3, 0, 1)}, [], V4_ZIP, True, True,
                 id="update-development-build"),
    pytest.param({**without(OLD, "dwmapi.dll"), "dwmapi.dll.off": b"v3 dwmapi"}, [], V4_ZIP, True,
                 True, id="update-turned-off"),
    pytest.param({**without(OLD, "UE4SS.dll"), "UE4SS.dll.bak": b"v3 UE4SS", "UE4SS.dll.new": b"v4"},
                 [], V4_ZIP, True, True, id="update-was-interrupted"),
    pytest.param(OLD, [], without(V4_ZIP, "ue4ss/UE4SS.dll"), True, True, id="update-fails"),
    pytest.param(OLD, [], V4_ZIP, False, True, id="update-tampered"),
    pytest.param(without(NEW, "ue4ss/UE4SS.dll"), [], V4_ZIP, True, True, id="reinstall"),
    pytest.param(without(OLD, "UE4SS.dll"), [], V4_ZIP, True, True, id="reinstall-old-layout"),
    pytest.param(NEW, [], V4_ZIP, True, False, id="already-new"),
    pytest.param({**OLD, **NEW}, [], V4_ZIP, True, False, id="already-new-both-layouts"),
    pytest.param({**OLD, "UE4SS.dll": real_dll(4, 1, 0)}, [], V4_ZIP, True, False, id="newer"),
])
def test_same_result_as_the_wizard(tmp_path, empty_game, win64, install, serve_ue4ss,
                                   before, args, zip_files, trusted, downloads) -> None:
    put(win64, before)
    code, output = install(*args, files=zip_files, trusted=trusted)
    assert code == 0, output

    wizard_game = str(tmp_path / "wizard")
    wizard_win64 = Path(setup_wizard.win64_dir(wizard_game))
    put(wizard_win64, {setup_wizard.GAME_EXE: b"", **before})
    urls = serve_ue4ss(zip_files, trusted=trusted)
    assert setup_wizard.install_ue4ss(wizard_game) is True
    assert setup_wizard.install_mod(wizard_game, str(ROOT / "mod" / "DRGTranslate")) is True

    assert tree(win64) == tree(wizard_win64)
    assert (setup_wizard.UE4SS_URL in output) is bool(urls) is downloads
    assert list((tmp_path / "temp").glob("UE4SS*")) == []  # ダウンロードしたものを残さない


@pytest.mark.parametrize("before", [
    pytest.param(OLD, id="may-not-work"),  # 新しい版で動かないことがある
    pytest.param(without(OLD, "UE4SS.dll"), id="not-loaded"),  # 入れ直すと、前の場所のものは読まれない
])
@pytest.mark.parametrize("other_mod", [False, True])
def test_names_the_other_mods(win64, install, before, other_mod) -> None:
    put(win64, {name: content for name, content in before.items()
                if other_mod or "BetterHud" not in name})
    code, output = install()
    assert code == 0, output
    assert ("BetterHud" in output) is other_mod


@pytest.mark.parametrize("before, trusted", [
    pytest.param({}, False, id="tampered"),
    pytest.param({"ue4ss": b""}, True, id="cannot-write"),  # フォルダを作れない
])
def test_failed_fresh_install_changes_nothing(win64, install, before, trusted) -> None:
    """入れられなければ MOD も入れず、手で入れる方法を案内して 0 以外で終わること。

    dwmapi.dll だけを置いてしまうと、ゲームが起動しなくなる。
    """
    put(win64, before)
    code, output = install(trusted=trusted)
    assert code == 1, output
    assert "UE4SS_v4.0.0.zip" in output
    assert without(tree(win64), setup_wizard.GAME_EXE) == before


def test_failed_fresh_install_is_not_taken_as_installed(empty_game, win64, install) -> None:
    """dwmapi.dll を置けなかったら、UE4SS.dll も残さないこと。"""
    put(win64, {"dwmapi.dll": PYTHON_DLL})
    with loaded(win64 / "dwmapi.dll"):
        code, output = install()
    assert code == 1, output
    assert setup_wizard.ue4ss_dir(empty_game) is None
    assert (win64 / "dwmapi.dll").read_bytes() == PYTHON_DLL


def test_failed_update_keeps_the_old_version(win64, install) -> None:
    """前の UE4SS.dll を .bak にできなければ、前の版のまま続け、途中のファイルを残さないこと。"""
    put(win64, {**OLD, "UE4SS.dll.bak": PYTHON_DLL})
    with loaded(win64 / "UE4SS.dll.bak"):
        code, output = install()
    assert code == 0, output
    after = tree(win64)
    assert after["UE4SS.dll"] == OLD["UE4SS.dll"]
    assert "UE4SS.dll.new" not in after


def test_uninstall_cleans_both_layouts(win64, install) -> None:
    """UE4SS を手で入れ替えた人は両方の Mods に MOD が残りうる。どちらからも外し、ほかは変えないこと。"""
    put(win64, OLD)
    put(win64, NEW)
    put(win64, {"Mods/DRGTranslate.bak/enabled.txt.off": b""})
    before = tree(win64)
    code, output = install("-Uninstall")
    assert code == 0, output
    after = tree(win64)
    for mods in ("Mods", "ue4ss/Mods"):
        lines = after.pop(f"{mods}/mods.txt").decode().splitlines()
        assert lines == ["ConsoleEnablerMod : 1", "BetterHud : 1"]
        assert after.pop(f"{mods}/mods.txt.bak") == before[f"{mods}/mods.txt"]
    assert after == {name: content for name, content in before.items()
                     if "DRGTranslate" not in name and not name.endswith("mods.txt")}


def test_uninstall_without_ue4ss(win64, install) -> None:
    code, output = install("-Uninstall")
    assert code == 0, output
    assert [p.name for p in win64.iterdir()] == [setup_wizard.GAME_EXE]
