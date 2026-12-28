"""install.ps1 を Windows PowerShell で実際に動かすテスト（Windows だけで走る）。

exe のウィザード（setup_wizard.py）と同じことをするスクリプトなので、同じ状態のゲームフォルダに
両方を動かして、結果が1バイトも違わないことを確かめる。

リポジトリルートから `python3 -m pytest bridge/test_install_ps1.py` で実行する。
"""

from __future__ import annotations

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


def real_dll(major: int, minor: int, patch: int) -> bytes:
    """本物の DLL の、版だけを書き換えたもの。PowerShell は本物の DLL からしか版を読めない。"""
    data = (Path(sys.base_prefix) / "python3.dll").read_bytes()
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


NO_PROXY = {"ue4ss/UE4SS.dll": real_dll(4, 0, 0)}  # dwmapi.dll が無い zip


@pytest.mark.parametrize("before, args, zip_files, trusted, downloads", [
    pytest.param({}, [], V4_ZIP, True, True, id="fresh"),
    pytest.param({}, ["-InstallUE4SS"], V4_ZIP, True, True, id="fresh-old-command"),
    pytest.param(OLD, [], V4_ZIP, True, True, id="update"),
    pytest.param({**OLD, "UE4SS.dll.bak": b"older", "dwmapi.dll.bak": b"older"}, [], V4_ZIP, True,
                 True, id="update-again"),
    pytest.param({**NEW, "ue4ss/UE4SS.dll": real_dll(3, 0, 1)}, [], V4_ZIP, True, True,
                 id="update-development-build"),
    pytest.param(OLD, [], NO_PROXY, True, True, id="update-fails"),
    pytest.param(OLD, [], V4_ZIP, False, True, id="update-tampered"),
    pytest.param(NEW, [], V4_ZIP, True, False, id="already-new"),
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


@pytest.mark.parametrize("other_mod", [False, True])
def test_names_the_other_mods_after_an_update(win64, install, other_mod) -> None:
    files = {name: content for name, content in OLD.items() if other_mod or "BetterHud" not in name}
    put(win64, files)
    code, output = install()
    assert code == 0, output
    assert ("BetterHud" in output) is other_mod


def test_failed_fresh_install_changes_nothing(win64, install) -> None:
    """入れられなければ MOD も入れず、手で入れる方法を案内して 0 以外で終わること。"""
    code, output = install(trusted=False)
    assert code == 1, output
    assert "UE4SS_v4.0.0.zip" in output
    assert [p.name for p in win64.iterdir()] == [setup_wizard.GAME_EXE]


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
