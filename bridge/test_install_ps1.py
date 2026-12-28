"""install.ps1 を Windows PowerShell で実際に動かすテスト（Windows だけで走る）。

exe のウィザード（setup_wizard.py）と同じことをするスクリプトなので、同じ状態のゲームフォルダに
両方を動かして、結果が1バイトも違わないことを確かめる。

リポジトリルートから `python3 -m pytest bridge/test_install_ps1.py` で実行する。
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

import setup_wizard

pytestmark = pytest.mark.skipif(os.name != "nt", reason="install.ps1 は Windows PowerShell で動く")

ROOT = Path(__file__).resolve().parent.parent
UNSAFE = "[Debug]\nGuiConsoleEnabled = 1\nEnableDumping = 1\n"
OLD_DLL = "v3 UE4SS"
OLD = {
    "UE4SS.dll": OLD_DLL,
    "dwmapi.dll": "v3 dwmapi",
    "UE4SS-settings.ini": UNSAFE,
    "Mods/mods.txt": "ConsoleEnablerMod : 1\nBetterHud : 1\nDRGTranslate : 0\n",
    "Mods/BetterHud/Scripts/main.lua": "-- user mod\n",
    "Mods/DRGTranslate/enabled.txt": "",
    "Mods/DRGTranslate/Scripts/config.lua": "-- edited by user\n",
}
NEW = {f"ue4ss/{name}": content for name, content in OLD.items() if name != "dwmapi.dll"}
NEW |= {"dwmapi.dll": "v4 dwmapi", "ue4ss/UE4SS.dll": "v4 UE4SS"}


def put(root: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode())


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def install(tmp_path, empty_game, install_ps1, make_ue4ss_zip):
    """install(*引数) で empty_game に対して動かし、(終了コード, 出力) を返す。

    ダウンロードは偽物の zip に差し替え、照合する SHA-256 も偽物のものにする。
    """
    zip_path = tmp_path / "ue4ss.zip"
    old_dll = next(iter(setup_wizard.UE4SS_OLD_DLLS))

    def run(*args: str, files: dict[str, str] | None = None, trusted: bool = True):
        data = make_ue4ss_zip(files) if files else make_ue4ss_zip()
        zip_path.write_bytes(data)

        def edit(script: str) -> str:
            script = script.replace(old_dll, sha256(OLD_DLL.encode()))
            return script.replace(setup_wizard.UE4SS_SHA256, sha256(data)) if trusted else script

        download = ("function Invoke-WebRequest { param($Uri, $OutFile, [switch]$UseBasicParsing) "
                    f"Copy-Item '{zip_path}' $OutFile }}")
        return install_ps1(empty_game, *args, edit=edit, before=download)

    return run


@pytest.mark.parametrize("before, answer, args", [
    pytest.param({}, "y", ["-InstallUE4SS"], id="fresh"),
    pytest.param(OLD, "y", ["-UpdateUE4SS"], id="update"),
    pytest.param({**OLD, "UE4SS.dll.bak": "older", "dwmapi.dll.bak": "older"}, "y",
                 ["-UpdateUE4SS"], id="update-again"),
    pytest.param(OLD, "n", [], id="keep-old"),
    pytest.param(NEW, "y", ["-UpdateUE4SS"], id="already-new"),
    pytest.param({**OLD, "UE4SS.dll": "user's own build"}, "y", ["-UpdateUE4SS"], id="unknown"),
])
def test_same_result_as_the_wizard(tmp_path, empty_game, win64, install, serve_ue4ss, monkeypatch,
                                   before, answer, args) -> None:
    put(win64, before)
    code, output = install(*args)
    assert code == 0, output

    wizard_game = str(tmp_path / "wizard")
    wizard_win64 = Path(setup_wizard.win64_dir(wizard_game))
    put(wizard_win64, {setup_wizard.GAME_EXE: "", **before})
    serve_ue4ss()
    monkeypatch.setattr(setup_wizard, "UE4SS_OLD_DLLS", {sha256(OLD_DLL.encode()): "v3.0.1"})
    monkeypatch.setattr("builtins.input", lambda prompt: answer)
    assert setup_wizard.install_ue4ss(wizard_game) is True
    assert setup_wizard.install_mod(wizard_game, str(ROOT / "mod" / "DRGTranslate")) is True

    assert tree(win64) == tree(wizard_win64)
    assert list((tmp_path / "temp").glob("UE4SS*")) == []  # ダウンロードしたものを残さない


def test_old_version_is_only_updated_on_request(win64, install) -> None:
    """付け方を知らせるだけで、頼まれなければ UE4SS を入れ替えないこと。"""
    put(win64, OLD)
    code, output = install()
    assert code == 0 and "-UpdateUE4SS" in output and "v3.0.1" in output
    assert (win64 / "UE4SS.dll").read_text() == OLD_DLL
    assert not (win64 / "UE4SS.dll.bak").exists()


@pytest.mark.parametrize("files, trusted", [
    ({"ue4ss/UE4SS.dll": "v4 UE4SS"}, True),  # dwmapi.dll が無い zip: 1つ目を入れ替えたあとで失敗する
    (None, False),
])
def test_failed_update_changes_nothing(tmp_path, win64, install, files, trusted) -> None:
    put(win64, OLD)
    before = tree(win64)
    code, output = install("-UpdateUE4SS", files=files, trusted=trusted)
    assert code == 1, output
    assert tree(win64) == before
    assert list((tmp_path / "temp").glob("UE4SS*")) == []


def test_tampered_zip_is_not_extracted(win64, install) -> None:
    code, output = install("-InstallUE4SS", trusted=False)
    assert code == 1, output
    assert [p.name for p in win64.iterdir()] == [setup_wizard.GAME_EXE]


def test_uninstall_cleans_both_layouts(win64, install) -> None:
    """UE4SS を手で入れ替えた人は両方の Mods に MOD が残りうる。どちらからも外し、ほかは変えないこと。"""
    put(win64, OLD)
    put(win64, NEW)
    put(win64, {"Mods/DRGTranslate.bak/enabled.txt.off": ""})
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
