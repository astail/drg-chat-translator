"""本物の UE4SS を GitHub から取ってきて、導入と更新ができることのテスト。

ほかのテストは偽物の zip を使うので、固定した SHA-256 の書き間違いや、配布 zip の配置・
設定項目・同梱 MOD が変わったことには気づけない。UE4SS の版を上げるときに必ず走らせる。

数十MB を取得するので、環境変数 UE4SS_TEST_DOWNLOAD=1 を付けたときだけ走る（CI は付けている）。

    UE4SS_TEST_DOWNLOAD=1 python3 -m pytest bridge/test_ue4ss_real_zip.py
"""

from __future__ import annotations

import io
import os
import urllib.request
import zipfile
from pathlib import Path

import pytest

import setup_wizard
from setup_wizard import MOD_NAME, UE4SS_VERSION, install_mod, install_ue4ss

pytestmark = pytest.mark.skipif(os.environ.get("UE4SS_TEST_DOWNLOAD") != "1",
                                reason="UE4SS_TEST_DOWNLOAD=1 を付けたときだけ走る")

ROOT = Path(__file__).resolve().parent.parent
MOD_SOURCE = str(ROOT / "mod" / MOD_NAME)


@pytest.fixture(autouse=True)
def say_yes(monkeypatch) -> None:
    monkeypatch.setattr("builtins.input", lambda prompt: "y")


def settings_of(path: Path) -> dict[str, str]:
    pairs = (line.split("=", 1) for line in path.read_text(encoding="utf-8-sig").splitlines()
             if "=" in line and not line.lstrip().startswith(";"))
    return {key.strip(): value.strip() for key, value in pairs}


def enabled_mods(mods: Path) -> set[str]:
    pairs = (line.split(":", 1) for line in (mods / "mods.txt").read_text("utf-8-sig").splitlines()
             if ":" in line and not line.lstrip().startswith(";"))
    return {name.strip() for name, value in pairs if value.strip() == "1"}


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_fresh_install(tmp_path, empty_game, win64, install_ps1) -> None:
    assert install_ue4ss(empty_game) is True
    assert install_mod(empty_game, MOD_SOURCE) is True

    root = win64 / "ue4ss"
    assert (win64 / "dwmapi.dll").is_file() and (root / "UE4SS.dll").is_file()
    # 項目の名前が変わると、書き込んだつもりで何も変わらない
    settings = settings_of(root / "UE4SS-settings.ini")
    assert setup_wizard.UE4SS_SAFE_SETTINGS.items() <= settings.items()
    # 同梱 MOD が増えると、「利用者が入れた MOD」と間違えたり、有効のまま残したりする
    assert setup_wizard.other_mods(str(root / "Mods")) == []
    assert enabled_mods(root / "Mods") == {"Keybinds", MOD_NAME}

    if os.name == "nt":  # install.ps1 も同じものを取ってきて、同じ結果になること
        game = str(tmp_path / "ps1")
        other = Path(setup_wizard.win64_dir(game))
        other.mkdir(parents=True)
        (other / setup_wizard.GAME_EXE).write_bytes(b"")
        code, output = install_ps1(game, "-InstallUE4SS")
        assert code == 0, output
        assert tree(other) == tree(win64)


@pytest.mark.parametrize("version", sorted(set(setup_wizard.UE4SS_OLD_DLLS.values())))
def test_update_from_an_old_version(empty_game, win64, version) -> None:
    """以前の版の本物の zip を入れた状態から更新できること（UE4SS.dll の SHA-256 で見分けている）。"""
    url = setup_wizard.UE4SS_URL.replace(UE4SS_VERSION, version)
    with urllib.request.urlopen(url, timeout=60) as resp:
        zipfile.ZipFile(io.BytesIO(resp.read())).extractall(win64)
    before = tree(win64)
    settings = "UE4SS-settings.ini"

    assert install_ue4ss(empty_game) is True
    after = tree(win64)
    changed = {name for name in before if after[name] != before[name]}
    assert changed == {"UE4SS.dll", "dwmapi.dll", settings}
    assert after.keys() - before.keys() == {"UE4SS.dll.bak", "dwmapi.dll.bak"}
    assert after["UE4SS.dll.bak"] == before["UE4SS.dll"]
    assert setup_wizard.UE4SS_SAFE_SETTINGS.items() <= settings_of(win64 / settings).items()
