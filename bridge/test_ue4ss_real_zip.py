"""本物の UE4SS を GitHub から取ってきて、導入と更新ができることのテスト。

ほかのテストは偽物の zip を使うので、固定した SHA-256 の書き間違いや、配布 zip の配置・
設定項目・同梱 MOD が変わったことには気づけない。UE4SS の版を上げるときに必ず走らせる。

数十MB を取得するので、環境変数 UE4SS_TEST_DOWNLOAD=1 を付けたときだけ走る（CI は付けている）。

    UE4SS_TEST_DOWNLOAD=1 python3 -m pytest bridge/test_ue4ss_real_zip.py
"""

from __future__ import annotations

import hashlib
import io
import os
import urllib.request
import zipfile
from pathlib import Path

import pefile
import pytest

import setup_wizard
from setup_wizard import MOD_NAME, RUNTIME_DLL, UE4SS_VERSION, install_mod, install_ue4ss

pytestmark = pytest.mark.skipif(os.environ.get("UE4SS_TEST_DOWNLOAD") != "1",
                                reason="UE4SS_TEST_DOWNLOAD=1 を付けたときだけ走る")

ROOT = Path(__file__).resolve().parent.parent
MOD_SOURCE = str(ROOT / "mod" / MOD_NAME)
# RUNTIME_VERSION の Visual C++ ランタイムを、そのまま包んだもの。関数の一覧を読むだけで、動かさない
RUNTIME_WHEEL = ("https://files.pythonhosted.org/packages/bf/da/59551ebe69a48da9365e0881d1b874f1fdcf8d9be2"
                 "fcc0ebd17686cbf856/msvc_runtime-14.29.30036-pp37-pypy37_pp73-win_amd64.whl")
RUNTIME_WHEEL_SHA256 = "50a3aea0b1f87f6e111b9f77b945fe96aa92b6fd924b69a0c50c2ba9e2554cd1"


def pe_table(data: bytes, name: str):
    """DLL の IMPORT（使う関数）か EXPORT（持っている関数）の表。"""
    pe = pefile.PE(data=data, fast_load=True)
    pe.parse_data_directories([pefile.DIRECTORY_ENTRY[f"IMAGE_DIRECTORY_ENTRY_{name}"]])
    return getattr(pe, f"DIRECTORY_ENTRY_{name}")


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


def check_install_ps1(tmp_path, install_ps1, before: dict[str, bytes], win64: Path) -> None:
    """Windows では install.ps1 も動かし、ウィザードと同じものを取ってきて同じ結果になるか見る。"""
    if os.name != "nt":
        return
    game = str(tmp_path / "ps1")
    other = Path(setup_wizard.win64_dir(game))
    for name, content in before.items():
        (other / name).parent.mkdir(parents=True, exist_ok=True)
        (other / name).write_bytes(content)
    code, output = install_ps1(game)
    assert code == 0, output
    assert tree(other) == tree(win64)


def test_loads_with_the_oldest_supported_runtime(empty_game, win64) -> None:
    """RUNTIME_VERSION の Visual C++ ランタイムに、UE4SS が使う関数がすべてあること。

    1つでも無いと UE4SS.dll を読み込めず、新しく入れた人はゲームが起動しなくなる。CI の Windows には
    新しいランタイムが入っているので、動かしてみるだけでは気づけない。
    """
    with urllib.request.urlopen(RUNTIME_WHEEL, timeout=60) as resp:
        wheel = resp.read()
    assert hashlib.sha256(wheel).hexdigest() == RUNTIME_WHEEL_SHA256
    with zipfile.ZipFile(io.BytesIO(wheel)) as z:
        runtime = {Path(name).name: z.read(name) for name in z.namelist() if name.endswith(".dll")}
    (win64 / RUNTIME_DLL).write_bytes(runtime[RUNTIME_DLL])
    assert setup_wizard.dll_version(str(win64 / RUNTIME_DLL))[:2] == setup_wizard.RUNTIME_VERSION
    assert setup_wizard.runtime_outdated(empty_game) is False

    missing = []
    with zipfile.ZipFile(io.BytesIO(setup_wizard.download_ue4ss())) as z:
        for used_by in ("ue4ss/UE4SS.dll", "dwmapi.dll"):
            for used in pe_table(z.read(used_by), "IMPORT"):
                dll = used.dll.decode().lower()
                if dll.startswith(("msvcp", "vcruntime", "concrt")):
                    exports = {s.name for s in pe_table(runtime[dll], "EXPORT").symbols}
                    missing += [(used_by, dll, f.name) for f in used.imports if f.name not in exports]
    assert missing == []


def test_fresh_install(tmp_path, empty_game, win64, install_ps1) -> None:
    before = tree(win64)
    assert install_ue4ss(empty_game) is True
    assert install_mod(empty_game, MOD_SOURCE) is True

    root = win64 / "ue4ss"
    assert (win64 / "dwmapi.dll").is_file() and (root / "UE4SS.dll").is_file()
    # DLL に版が入っていないと、起動するたびに「古い」と見なして取り直してしまう
    assert setup_wizard.ue4ss_outdated(empty_game) is False
    # 項目の名前が変わると、書き込んだつもりで何も変わらない
    settings = settings_of(root / "UE4SS-settings.ini")
    assert setup_wizard.UE4SS_SAFE_SETTINGS.items() <= settings.items()
    # 同梱 MOD が増えると、「利用者が入れた MOD」と間違えたり、有効のまま残したりする
    assert setup_wizard.other_mods(str(root / "Mods")) == []
    assert enabled_mods(root / "Mods") == {"Keybinds", MOD_NAME}
    check_install_ps1(tmp_path, install_ps1, before, win64)


def test_update_from_v3(tmp_path, empty_game, win64, install_ps1) -> None:
    """v0.8.4 までが入れていた v3.0.1 の本物の zip を入れた状態から、更新できること。"""
    url = setup_wizard.UE4SS_URL.replace(UE4SS_VERSION, "v3.0.1")
    with urllib.request.urlopen(url, timeout=60) as resp:
        zipfile.ZipFile(io.BytesIO(resp.read())).extractall(win64)
    before = tree(win64)
    settings = "UE4SS-settings.ini"
    assert setup_wizard.ue4ss_outdated(empty_game) is True

    assert install_ue4ss(empty_game) is True
    after = tree(win64)
    changed = {name for name in before if after[name] != before[name]}
    assert changed == {"UE4SS.dll", settings}
    assert after.keys() - before.keys() == {"UE4SS.dll.bak"}
    assert after["UE4SS.dll.bak"] == before["UE4SS.dll"]
    assert setup_wizard.UE4SS_SAFE_SETTINGS.items() <= settings_of(win64 / settings).items()
    assert setup_wizard.ue4ss_outdated(empty_game) is False

    assert install_mod(empty_game, MOD_SOURCE) is True
    check_install_ps1(tmp_path, install_ps1, before, win64)
