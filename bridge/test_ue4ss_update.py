"""入っている UE4SS が古ければ、聞かずに新しいバージョンへ入れ替えることのテスト。

v0.8.4 までは v3.0.1 を入れていた。入れ替えるのは UE4SS.dll だけで、置き場所は前のまま。
利用者のほかの MOD・mods.txt・設定には触らない。できなければ、前のバージョンに戻して続ける。

リポジトリルートから `python3 -m pytest bridge/test_ue4ss_update.py` で実行する。
"""

from __future__ import annotations

import logging
import os

import pytest

import drg_bridge
import i18n
import setup_wizard
from conftest import OLD_RUNTIME, UE4SS_V4_FILES, fake_dll
from setup_wizard import RUNTIME_DLL, RUNTIME_URL, install_ue4ss, runtime_outdated, ue4ss_outdated

V3 = b"v3 UE4SS"  # v3.0.1 以前の DLL には、版の情報が入っていない
V4 = UE4SS_V4_FILES["ue4ss/UE4SS.dll"]
V4_RUNTIME = fake_dll("runtime", 14, 29, 30036)  # v4 を読み込める、いちばん古いもの
OLD_FILES = {
    "UE4SS.dll": V3,
    "dwmapi.dll": b"v3 dwmapi",
    "UE4SS-settings.ini": b"[Debug]\nGuiConsoleEnabled = 0\nEnableDumping = 0\n",
    "UE4SS.log": b"last session\n",
    "Mods/mods.txt": b"ConsoleEnablerMod : 0\nKeybinds : 1\nDRGTranslate : 1\n",
    "Mods/ConsoleEnablerMod/Scripts/main.lua": b"",
    "Mods/DRGTranslate/Scripts/main.lua": b'local MOD_VERSION = "0.8.4"\n',
    "Mods/DRGTranslate.bak/Scripts/main.lua": b"",
    "Mods/Keybinds/Scripts/main.lua": b"",
    "Mods/shared/UEHelpers/UEHelpers.lua": b"",
}
UPDATED = {**OLD_FILES, "UE4SS.dll": V4, "UE4SS.dll.bak": V3}


class Killed(BaseException):
    """窓を閉じられた・電源が切れた。以後のファイル操作は何もできない。"""


# v4 より前の開発版。配置は v4 と同じで、dwmapi.dll だけが ue4ss の外にある
DEV_FILES = {f"ue4ss/{name}": content for name, content in OLD_FILES.items() if name != "dwmapi.dll"}
DEV_FILES |= {"dwmapi.dll": b"dev dwmapi", "ue4ss/UE4SS.dll": fake_dll("dev", 3, 0, 1)}


def put(root, files: dict[str, bytes]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def tree(root) -> dict[str, bytes]:
    """ゲーム本体を除く全ファイルの名前と中身。"""
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file() and p.name != setup_wizard.GAME_EXE}


@pytest.fixture(autouse=True)
def never_ask(monkeypatch) -> None:
    def fail(prompt: str) -> str:
        raise AssertionError(f"聞かずに進めること: {prompt}")

    monkeypatch.setattr("builtins.input", fail)


@pytest.fixture
def old(win64):
    """以前の DRGTranslate が UE4SS v3.0.1 を入れたゲームフォルダの Win64。"""
    put(win64, OLD_FILES)
    return win64


@pytest.fixture(params=["wizard", "startup"])
def update(request, empty_game, monkeypatch, capsys, caplog):
    """更新する2つの場面（セットアップと、ふだんの起動）。動かして、利用者に見える文を返す。"""
    monkeypatch.setattr(setup_wizard, "find_game", lambda: empty_game)

    def run() -> str:
        if request.param == "wizard":
            assert install_ue4ss(empty_game) is True
            return capsys.readouterr().out
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="drgtl"):
            drg_bridge.update_ue4ss()
        return caplog.text

    return run


def test_replaces_only_the_dll(old, serve_ue4ss, update) -> None:
    """ほかは変えず、ue4ss フォルダも作らないこと（作るとそちらが使われ、ほかの MOD が読まれない）。"""
    urls = serve_ue4ss()
    assert setup_wizard.UE4SS_VERSION in update()
    assert tree(old) == UPDATED
    assert urls == [setup_wizard.UE4SS_URL]

    update()  # 更新済みなら、もう取りにいかない
    assert tree(old) == UPDATED
    assert len(urls) == 1


@pytest.mark.parametrize("dll, outdated", [
    pytest.param(V3, True, id="v3.0.1"),
    pytest.param(fake_dll("dev", 3, 0, 1), True, id="v4 より前の開発版"),
    pytest.param(b"", True, id="空のファイル"),
    pytest.param(V4[:-10], True, id="途中までしか書かれていない"),
    pytest.param(V4, False, id="v4.0.0"),
    pytest.param(fake_dll("new", 4, 0, 1), False, id="v4.0.1"),
    pytest.param(fake_dll("new", 4, 1, 0), False, id="v4.1.0"),
    pytest.param(fake_dll("new", 5, 0, 0), False, id="v5.0.0"),
])
def test_only_older_versions_are_outdated(empty_game, win64, dll, outdated) -> None:
    """利用者が自分で新しいバージョンを入れていたら、古いバージョンに戻さないこと。"""
    put(win64, {"UE4SS.dll": dll})
    assert ue4ss_outdated(empty_game) is outdated


@pytest.mark.parametrize("version", [(4, 0, 1), (4, 1, 0), (5, 0, 0)])
def test_next_version_updates_v4_users_once(empty_game, win64, monkeypatch, version) -> None:
    """UE4SS_VERSION を上げたら v4.0.0 の人も更新し、そのあとは起動するたびに取り直さないこと。"""
    monkeypatch.setattr(setup_wizard, "UE4SS_VERSION", "v%d.%d.%d" % version)
    put(win64, {"ue4ss/UE4SS.dll": V4})
    assert ue4ss_outdated(empty_game) is True
    put(win64, {"ue4ss/UE4SS.dll": fake_dll("次の版", *version)})
    assert ue4ss_outdated(empty_game) is False


@pytest.mark.parametrize("dll, outdated", [
    pytest.param(None, True, id="無い"),
    pytest.param(OLD_RUNTIME, True, id="14.28"),
    pytest.param(b"", True, id="空のファイル"),
    pytest.param(fake_dll("runtime", 14, 29, 30036), False, id="14.29"),
    pytest.param(fake_dll("runtime", 14, 51, 36231), False, id="14.51"),
    pytest.param(fake_dll("runtime", 15, 0, 0), False, id="15.0"),
])
def test_old_runtimes_cannot_load_ue4ss(empty_game, system32, dll, outdated) -> None:
    if dll is not None:
        put(system32, {RUNTIME_DLL: dll})
    assert runtime_outdated(empty_game) is outdated


@pytest.mark.parametrize("first, second", [
    ("game/Win64", "Windows/System32"),  # ゲームは、exe と同じフォルダにある DLL を先に使う
    ("Windows/Sysnative", "Windows/System32"),  # 32 ビットの Python では、System32 が別のものになる
])
def test_runtime_that_the_game_uses(tmp_path, system32, monkeypatch, first, second) -> None:
    monkeypatch.setattr(setup_wizard, "win64_dir", lambda game: str(tmp_path / "game/Win64"))
    for used, other, outdated in [(OLD_RUNTIME, V4_RUNTIME, True), (V4_RUNTIME, OLD_RUNTIME, False)]:
        put(tmp_path, {f"{first}/{RUNTIME_DLL}": used, f"{second}/{RUNTIME_DLL}": other})
        assert runtime_outdated("game") is outdated


def test_newer_version_is_left_alone(old, serve_ue4ss, update) -> None:
    put(old, {"UE4SS.dll": fake_dll("新しいバージョン", 4, 1, 0)})
    before, urls = tree(old), serve_ue4ss()
    update()
    assert tree(old) == before
    assert urls == []


def test_development_build_in_the_new_layout(win64, serve_ue4ss, update) -> None:
    """v4 より前の開発版は、配置が v4 と同じ。"""
    put(win64, DEV_FILES)
    serve_ue4ss()
    update()
    assert tree(win64) == {
        **DEV_FILES, "ue4ss/UE4SS.dll": V4, "ue4ss/UE4SS.dll.bak": DEV_FILES["ue4ss/UE4SS.dll"]}


def test_ue4ss_that_was_turned_off_stays_off(old, serve_ue4ss, update) -> None:
    """README の案内どおり dwmapi.dll の名前を変えて UE4SS を止めている人の、UE4SS を有効に戻さないこと。"""
    (old / "dwmapi.dll").rename(old / "dwmapi.dll.off")
    serve_ue4ss()
    update()
    assert not (old / "dwmapi.dll").exists()
    assert (old / "UE4SS.dll").read_bytes() == V4


@pytest.mark.parametrize("other_mod", [False, True])
def test_names_the_other_mods(old, serve_ue4ss, update, other_mod) -> None:
    """ほかの MOD は新しいバージョンで動かないことがある。落ちたときに原因が分かるよう、名前を挙げること。"""
    if other_mod:
        put(old, {"Mods/BetterHud/Scripts/main.lua": b"-- user mod\n"})
    serve_ue4ss()
    assert ("BetterHud" in update()) is other_mod
    assert (old / "UE4SS.dll").read_bytes() == V4


@pytest.mark.parametrize("files, trusted", [
    ({"ue4ss/UE4SS.dll": b"tampered"}, False),
    ({"UE4SS.dll": b"not where we expect it"}, True),
])
def test_bad_download_keeps_the_old_version(old, serve_ue4ss, update, files, trusted) -> None:
    """SHA-256 が合わない・中身が想定と違う zip では何も変えず、知らせて続けること。"""
    serve_ue4ss(files, trusted=trusted)
    assert setup_wizard.UE4SS_VERSION in update().splitlines()[-1]
    assert tree(old) == OLD_FILES


def test_no_network_keeps_the_old_version_and_retries_next_time(old, serve_ue4ss, update,
                                                                monkeypatch) -> None:
    def offline(*args, **kwargs):
        raise OSError("no network")

    monkeypatch.setattr(setup_wizard.urllib.request, "urlopen", offline)
    assert "no network" in update()
    assert tree(old) == OLD_FILES

    serve_ue4ss()
    update()
    assert tree(old) == UPDATED


def still_works() -> str:
    """更新できなくても、前のバージョンのままで翻訳は動くと伝える部分。"""
    return i18n.t("w.ue4ss.update_failed", new="", err="|").split("|")[1]


def test_old_runtime_keeps_the_old_version_until_it_is_updated(old, system32, serve_ue4ss,
                                                               update) -> None:
    """読み込めない版に入れ替えると、MOD が黙って動かなくなる。入れるものを知らせ、入れたら更新すること。"""
    put(system32, {RUNTIME_DLL: OLD_RUNTIME})
    urls = serve_ue4ss()
    said = update()
    assert RUNTIME_URL in said and still_works() in said
    assert tree(old) == OLD_FILES
    assert urls == []

    put(system32, {RUNTIME_DLL: V4_RUNTIME})
    assert RUNTIME_URL not in update()
    assert tree(old) == UPDATED


def test_tells_why_an_installed_v4_cannot_be_loaded(win64, system32, serve_ue4ss, update) -> None:
    """ゲームのフォルダごと別の PC に移した人など。ゲームが起動しないので、理由が分かるように。"""
    put(win64, {**DEV_FILES, "ue4ss/UE4SS.dll": V4})
    before, urls = tree(win64), serve_ue4ss()
    said = update()
    assert RUNTIME_URL in said and still_works() not in said
    assert tree(win64) == before
    assert urls == []


@pytest.mark.parametrize("fails_at", [1, 2])
def test_failure_halfway_rolls_back(old, serve_ue4ss, update, monkeypatch, fails_at) -> None:
    """入れ替えの途中で失敗したら、元どおりに戻ること。"""
    real, calls = os.replace, []

    def flaky(src, dst):
        calls.append(dst)
        if len(calls) == fails_at:
            raise PermissionError("in use")
        real(src, dst)

    serve_ue4ss()
    monkeypatch.setattr(setup_wizard.os, "replace", flaky)
    assert "in use" in update()
    assert len(calls) >= fails_at
    assert tree(old) == OLD_FILES


@pytest.mark.parametrize("files, folder", [(OLD_FILES, ""), (DEV_FILES, "ue4ss/")])
@pytest.mark.parametrize("renames", [0, 1, 2])
@pytest.mark.parametrize("how", ["killed", "locked"])
def test_stopped_halfway_is_finished_next_time(win64, serve_ue4ss, update, monkeypatch,
                                               files, folder, renames, how) -> None:
    """どこで止まっても、次の起動で v4.0.0 がそろうこと。

    UE4SS.dll が無いままになると、MOD が読まれない。v4 の dwmapi.dll なら、ゲームも起動しなくなる。
    """
    put(win64, files)
    real, done = os.replace, []

    def replace(src, dst):
        if len(done) >= renames:  # この先は、元に戻すこともできない
            raise Killed if how == "killed" else PermissionError("in use")
        done.append(dst)
        real(src, dst)

    serve_ue4ss()
    monkeypatch.setattr(setup_wizard.os, "replace", replace)
    try:
        update()
    except Killed:
        pass
    monkeypatch.setattr(setup_wizard.os, "replace", real)
    update()
    dll = f"{folder}UE4SS.dll"
    assert tree(win64) == {**files, dll: V4, f"{dll}.bak": files[dll]}


@pytest.mark.parametrize("files, folder", [(OLD_FILES, ""), (DEV_FILES, "ue4ss/")])
def test_quarantined_new_dll_rolls_back(win64, serve_ue4ss, update, monkeypatch, files,
                                        folder) -> None:
    """置く直前にウイルス対策ソフトが新しい DLL を消しても、前の DLL に戻ること。"""
    put(win64, files)
    serve_ue4ss()
    real = os.replace

    def replace(src, dst):
        real(src, dst)
        if str(dst).endswith(".bak"):
            (win64 / f"{folder}UE4SS.dll.new").unlink()

    monkeypatch.setattr(setup_wizard.os, "replace", replace)
    update()
    assert tree(win64) == files


def test_old_backups_do_not_stop_the_update(old, serve_ue4ss, update) -> None:
    """手で v3.0.1 に戻したあとでも更新できること（.bak が残っていても止まらない）。"""
    put(old, {"UE4SS.dll.bak": b"older"})
    serve_ue4ss()
    update()
    assert tree(old) == UPDATED


@pytest.mark.skipif(os.name != "nt", reason="読み込み中の DLL を上書きできないのは Windows だけ")
def test_works_while_the_game_is_running(old, serve_ue4ss, update) -> None:
    """ゲームが UE4SS.dll を読み込んでいても入れ替えられること（使われるのは次の起動から）。"""
    import _ctypes
    import sys
    from pathlib import Path

    dll = old / "UE4SS.dll"
    dll.write_bytes((Path(sys.base_prefix) / "python3.dll").read_bytes())
    handle = _ctypes.LoadLibrary(str(dll))
    try:
        serve_ue4ss()
        update()
        assert dll.read_bytes() == V4
    finally:
        _ctypes.FreeLibrary(handle)


def test_startup_does_nothing_without_the_mod(empty_game, old, serve_ue4ss, monkeypatch) -> None:
    """DRGTranslate を入れていないゲームフォルダの UE4SS には触らないこと。"""
    (old / "Mods/DRGTranslate/Scripts/main.lua").unlink()
    before, urls = tree(old), serve_ue4ss()
    monkeypatch.setattr(setup_wizard, "find_game", lambda: empty_game)
    drg_bridge.update_ue4ss()
    assert tree(old) == before
    assert urls == []


def test_startup_tells_when_the_dll_is_gone(empty_game, old, serve_ue4ss, monkeypatch,
                                            caplog) -> None:
    """ウイルス対策ソフトに消されたとき。黙っていると、MOD が動かない理由が分からない。"""
    (old / "UE4SS.dll").unlink()
    before, urls = tree(old), serve_ue4ss()
    monkeypatch.setattr(setup_wizard, "find_game", lambda: empty_game)
    drg_bridge.update_ue4ss()
    assert [r.getMessage() for r in caplog.records] == [i18n.t("w.ue4ss.gone")]
    assert tree(old) == before
    assert urls == []


def test_startup_without_the_game_does_nothing(serve_ue4ss) -> None:
    urls = serve_ue4ss()
    drg_bridge.update_ue4ss()  # conftest で find_game は None。例外にならないこと
    assert urls == []
