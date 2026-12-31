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
from setup_wizard import RUNTIME_DLL, RUNTIME_URL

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
# ゲームは、exe と同じフォルダにある DLL を、System32 のものより先に使う
OLD_RUNTIME = {RUNTIME_DLL: real_dll(14, 28, 29334)}  # Steam がゲームと一緒に入れるもの
NEW_RUNTIME = {RUNTIME_DLL: real_dll(14, 29, 30036)}  # v4 を読み込める、いちばん古いもの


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

    def run(*args: str, files: dict[str, bytes] = V4_ZIP, trusted: bool = True,
            before: str = ""):
        data = make_ue4ss_zip(files)
        zip_path.write_bytes(data)

        def edit(script: str) -> str:
            digest = hashlib.sha256(data).hexdigest()
            return script.replace(setup_wizard.UE4SS_SHA256, digest) if trusted else script

        download = ("function Invoke-WebRequest { param($Uri, $OutFile, [switch]$UseBasicParsing) "
                    f"Copy-Item '{zip_path}' $OutFile }}")
        return install_ps1(empty_game, *args, edit=edit, before=f"{download}\n{before}")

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
    pytest.param({**OLD, **OLD_RUNTIME}, [], V4_ZIP, True, False, id="old-runtime"),
    pytest.param({**NEW, **OLD_RUNTIME}, [], V4_ZIP, True, False, id="already-new-old-runtime"),
    pytest.param({**OLD, **NEW_RUNTIME}, [], V4_ZIP, True, True, id="lowest-runtime"),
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
    assert (RUNTIME_URL in output) is (before.get(RUNTIME_DLL) == OLD_RUNTIME[RUNTIME_DLL])
    assert list((tmp_path / "temp").glob("UE4SS*")) == []  # ダウンロードしたものを残さない


@pytest.mark.parametrize("before", [
    pytest.param(OLD, id="may-not-work"),  # 新しいバージョンで動かないことがある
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


@pytest.mark.parametrize("before, windows", [
    pytest.param(OLD_RUNTIME, "$env:SystemRoot", id="too-old"),
    pytest.param({}, "'C:\\nowhere'", id="not-installed"),
])
def test_fresh_install_waits_for_the_runtime(win64, install, before, windows) -> None:
    """Visual C++ ランタイムが古いまま v4 を入れると、ゲームが起動しなくなる。何も置かず、理由を知らせること。"""
    put(win64, before)
    code, output = install(before=f"$env:SystemRoot = {windows}")
    assert code == 1, output
    assert RUNTIME_URL in output
    assert "UE4SS_v4.0.0.zip" not in output  # 手で入れる案内を出すと、起動しなくなる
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
    """前の UE4SS.dll を .bak にできなければ、前のバージョンのまま続け、途中のファイルを残さないこと。"""
    put(win64, {**OLD, "UE4SS.dll.bak": PYTHON_DLL})
    with loaded(win64 / "UE4SS.dll.bak"):
        code, output = install()
    assert code == 0, output
    after = tree(win64)
    assert after["UE4SS.dll"] == OLD["UE4SS.dll"]
    assert "UE4SS.dll.new" not in after


CMDLET = "Microsoft.PowerShell.Management"


def test_quarantined_new_dll_rolls_back(win64, install) -> None:
    """置く直前にウイルス対策ソフトが新しい DLL を消しても、前の DLL に戻ること。"""
    put(win64, OLD)
    code, output = install(before=(
        f"function Move-Item {{ {CMDLET}\\Move-Item @args; if ([string]$args[1] -like '*UE4SS.dll.bak') "
        "{ Remove-Item ($args[0] + '.new') -Force } }"))
    assert code == 0, output
    after = tree(win64)
    assert after["UE4SS.dll"] == OLD["UE4SS.dll"]
    assert not any(name.startswith("ue4ss/") for name in after)


def dlls(win64: Path) -> dict[str, bytes]:
    """置いてある DLL と、書きかけのもの（.new）。"""
    return {name: content for name, content in tree(win64).items() if ".dll" in name}


def test_quarantined_dll_does_not_stop_the_game(win64, install) -> None:
    """置いた UE4SS.dll をウイルス対策ソフトがすぐ消したら、dwmapi.dll を置かないこと。"""
    code, output = install(before=(
        f"function Move-Item {{ {CMDLET}\\Move-Item @args; "
        "if ([string]$args[1] -like '*Win64*UE4SS.dll') { Remove-Item $args[1] -Force } }"))
    assert code == 1, output
    assert dlls(win64) == {}


@pytest.mark.parametrize("before_moving, left", [
    ("UE4SS.dll", {"ue4ss/UE4SS.dll.new", "dwmapi.dll.new"}),
    ("dwmapi.dll", {"ue4ss/UE4SS.dll", "dwmapi.dll.new"}),
])
def test_killed_fresh_install_is_finished_next_time(win64, install, before_moving, left) -> None:
    """DLL を置く前に窓を閉じられても、次で dwmapi.dll までそろうこと。"""
    code, output = install(before=(
        f"function Move-Item {{ if ([string]$args[1] -like '*Win64*{before_moving}') {{ exit 9 }}; "
        f"{CMDLET}\\Move-Item @args }}"))
    assert code == 9, output
    assert dlls(win64).keys() == left
    code, output = install()
    assert code == 0, output
    assert dlls(win64) == {name: V4_ZIP[name] for name in ("dwmapi.dll", "ue4ss/UE4SS.dll")}


def test_old_zip_next_to_files_of_the_new_layout(win64, install) -> None:
    """-UE4SSVersion で v3 を選んだとき、v3 の zip に無いファイルが残っていても入ること。

    v3 は、v4 には古すぎる Visual C++ ランタイムでも動く。
    """
    put(win64, {"ue4ss/Mods/mods.txt": b"BetterHud : 1\n", **OLD_RUNTIME})
    zip_files = without(OLD, "Mods/BetterHud/Scripts/main.lua", "Mods/DRGTranslate/enabled.txt",
                        "Mods/DRGTranslate/Scripts/config.lua")
    code, output = install("-UE4SSVersion", "v3.0.0", files=zip_files)
    assert code == 0, output
    assert (win64 / "UE4SS.dll").read_bytes() == OLD["UE4SS.dll"]
    assert (win64 / "ue4ss/Mods/mods.txt").read_bytes() == b"BetterHud : 1\n"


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
