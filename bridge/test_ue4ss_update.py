"""以前の DRGTranslate が入れた UE4SS v3.0.1 を、セットアップで更新することのテスト。

更新するのは DLL 2つだけで、置き場所は前のまま。利用者のほかの MOD・mods.txt・設定には触らない。
MOD は v3.0.1 でも動くので、断られたときや失敗したときは今のまま続ける。

リポジトリルートから `python3 -m pytest bridge/test_ue4ss_update.py` で実行する。
"""

from __future__ import annotations

import hashlib
import os

import pytest

import setup_wizard
from setup_wizard import install_ue4ss

OLD_FILES = {
    "UE4SS.dll": "v3 UE4SS",
    "dwmapi.dll": "v3 dwmapi",
    "UE4SS-settings.ini": "[Debug]\nGuiConsoleEnabled = 0\nEnableDumping = 0\n",
    "UE4SS.log": "last session\n",
    "Mods/mods.txt": "ConsoleEnablerMod : 0\nKeybinds : 1\nDRGTranslate : 1\n",
    "Mods/ConsoleEnablerMod/Scripts/main.lua": "",
    "Mods/DRGTranslate/Scripts/main.lua": "",
    "Mods/DRGTranslate.bak/Scripts/main.lua": "",
    "Mods/Keybinds/Scripts/main.lua": "",
    "Mods/shared/UEHelpers/UEHelpers.lua": "",
}


def put(root, files: dict[str, str]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode())


def tree(root) -> dict[str, str]:
    """ゲーム本体を除く全ファイルの名前と中身。"""
    return {p.relative_to(root).as_posix(): p.read_bytes().decode()
            for p in root.rglob("*") if p.is_file() and p.name != setup_wizard.GAME_EXE}


@pytest.fixture
def old(win64, monkeypatch):
    """以前の DRGTranslate が UE4SS v3.0.1 を入れたゲームフォルダの Win64。"""
    put(win64, OLD_FILES)
    digest = hashlib.sha256(OLD_FILES["UE4SS.dll"].encode()).hexdigest()
    monkeypatch.setattr(setup_wizard, "UE4SS_OLD_DLLS", {digest: "v3.0.1"})
    return win64


@pytest.fixture
def answer(monkeypatch):
    """質問への答え。聞かれた文が溜まるリストを返す。"""
    def set_answer(text: str) -> list[str]:
        asked: list[str] = []

        def fake_input(prompt: str) -> str:
            asked.append(prompt)
            return text

        monkeypatch.setattr("builtins.input", fake_input)
        return asked

    return set_answer


UPDATED = {
    **OLD_FILES,
    "UE4SS.dll": "v4 UE4SS",
    "dwmapi.dll": "v4 dwmapi",
    "UE4SS.dll.bak": "v3 UE4SS",
    "dwmapi.dll.bak": "v3 dwmapi",
}


def test_update_replaces_only_the_two_dlls(empty_game, old, serve_ue4ss, answer) -> None:
    """DLL 以外は変えず、ue4ss フォルダも作らないこと（作るとそちらが使われ、ほかの MOD が読まれない）。"""
    serve_ue4ss()
    asked = answer("y")
    assert install_ue4ss(empty_game) is True
    assert tree(old) == UPDATED
    assert len(asked) == 1

    # もう一度セットアップしても、更新済みなので聞かない
    assert install_ue4ss(empty_game) is True
    assert tree(old) == UPDATED
    assert len(asked) == 1


def test_no_leaves_everything_alone(empty_game, old, serve_ue4ss, answer) -> None:
    urls = serve_ue4ss()
    answer("n")
    assert install_ue4ss(empty_game) is True
    assert tree(old) == OLD_FILES
    assert urls == []


@pytest.mark.parametrize("other_mod, result", [(False, UPDATED), (True, OLD_FILES)])
def test_enter_updates_only_without_other_mods(empty_game, old, serve_ue4ss, answer, capsys,
                                               other_mod, result) -> None:
    """ほかの MOD が新しい版で動くかは分からないので、あれば名前を挙げ、Enter だけでは更新しないこと。"""
    extra = {"Mods/BetterHud/Scripts/main.lua": "-- user mod\n"} if other_mod else {}
    put(old, extra)
    serve_ue4ss()
    answer("")
    assert install_ue4ss(empty_game) is True
    assert tree(old) == {**result, **extra}
    assert ("BetterHud" in capsys.readouterr().out) is other_mod


@pytest.mark.parametrize("where", ["", "ue4ss"])
def test_does_not_ask_about_an_unknown_ue4ss(empty_game, old, serve_ue4ss, answer, where) -> None:
    """利用者が自分で入れた版（新しい版や開発版）には触らないこと。"""
    put(old / where, {"UE4SS.dll": "someone else's build"})
    before = tree(old)
    urls, asked = serve_ue4ss(), answer("y")
    assert install_ue4ss(empty_game) is True
    assert tree(old) == before
    assert urls == [] and asked == []


@pytest.mark.parametrize("files, trusted", [
    ({"dwmapi.dll": "v4 dwmapi", "ue4ss/UE4SS.dll": "tampered"}, False),
    ({"dwmapi.dll": "v4 dwmapi", "UE4SS.dll": "not where we expect it"}, True),
])
def test_bad_download_keeps_the_old_version(empty_game, old, serve_ue4ss, answer, capsys,
                                            files, trusted) -> None:
    """SHA-256 が合わない・中身が想定と違う zip では何も変えず、今の版のまま続けること。"""
    serve_ue4ss(files, trusted=trusted)
    answer("y")
    assert install_ue4ss(empty_game) is True
    assert tree(old) == OLD_FILES
    assert "v3.0.1" in capsys.readouterr().out.splitlines()[-1]


def test_no_network_keeps_the_old_version(empty_game, old, answer, monkeypatch) -> None:
    def offline(*args, **kwargs):
        raise OSError("no network")

    monkeypatch.setattr(setup_wizard.urllib.request, "urlopen", offline)
    answer("y")
    assert install_ue4ss(empty_game) is True
    assert tree(old) == OLD_FILES


@pytest.mark.parametrize("fails_at", [1, 2, 3, 4])
def test_failure_halfway_rolls_back(empty_game, old, serve_ue4ss, answer, monkeypatch,
                                    fails_at) -> None:
    """入れ替えの途中で失敗しても、新旧が混ざらず、元どおりに戻ること。"""
    real, calls = os.replace, []

    def flaky(src, dst):
        calls.append(dst)
        if len(calls) == fails_at:
            raise PermissionError("in use")
        real(src, dst)

    serve_ue4ss()
    answer("y")
    monkeypatch.setattr(setup_wizard.os, "replace", flaky)
    assert install_ue4ss(empty_game) is True
    assert len(calls) >= fails_at
    assert tree(old) == OLD_FILES


def test_updating_again_replaces_the_old_backup(empty_game, old, serve_ue4ss, answer) -> None:
    """手で v3.0.1 に戻したあとでも、もう一度更新できること（.bak が残っていても止まらない）。"""
    put(old, {"UE4SS.dll.bak": "older", "dwmapi.dll.bak": "older"})
    serve_ue4ss()
    answer("y")
    assert install_ue4ss(empty_game) is True
    assert tree(old) == UPDATED
