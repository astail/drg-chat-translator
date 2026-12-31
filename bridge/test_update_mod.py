"""起動時にゲームフォルダの古い MOD を入れ替えることの回帰テスト。

zip を展開して settings.ini だけ前のフォルダから持ってくると、セットアップが走らず、
ゲームフォルダの MOD が古いまま残っていた。

リポジトリルートから `python3 -m pytest bridge/test_update_mod.py` で実行する。
"""

from __future__ import annotations

import logging
import threading

import pytest

import drg_bridge
import setup_wizard
from drg_bridge import VERSION, update_mod
from setup_wizard import MOD_NAME


def _main_lua(version: str) -> str:
    return f'local Cfg = require("config")\nlocal MOD_VERSION = "{version}"\n'


@pytest.fixture
def game(tmp_path, monkeypatch):
    """前のバージョンの MOD が入っているゲームフォルダと、exe に同梱の MOD。"""
    game_dir = tmp_path / "game"
    mods = game_dir / "FSD" / "Binaries" / "Win64" / "Mods"
    src = tmp_path / "bundle" / "mod" / MOD_NAME
    (src / "Scripts").mkdir(parents=True)
    (src / "enabled.txt").write_text("", encoding="utf-8")
    (src / "Scripts" / "main.lua").write_text(_main_lua(VERSION), encoding="utf-8")
    monkeypatch.setattr(setup_wizard, "find_game", lambda: str(game_dir))
    monkeypatch.setattr(drg_bridge, "bundled", lambda *p: str(tmp_path / "bundle" / "/".join(p)))
    return game_dir, mods


def _install(mods, version: str) -> None:
    scripts = mods / MOD_NAME / "Scripts"
    scripts.mkdir(parents=True)
    (mods / MOD_NAME / "enabled.txt").write_text("", encoding="utf-8")
    (scripts / "main.lua").write_text(_main_lua(version), encoding="utf-8")


def test_old_mod_is_replaced(game, caplog) -> None:
    game_dir, mods = game
    _install(mods, "0.0.1")
    with caplog.at_level(logging.INFO, logger="drgtl"):
        update_mod()
    assert setup_wizard.installed_mod_version(str(game_dir)) == VERSION
    backup = mods / f"{MOD_NAME}.bak"
    assert "0.0.1" in (backup / "Scripts" / "main.lua").read_text(encoding="utf-8")
    assert not (backup / "enabled.txt").exists()  # 退避した方は UE4SS に読ませない
    assert any("0.0.1" in r.getMessage() and VERSION in r.getMessage() for r in caplog.records)


def test_mod_in_the_new_layout_is_replaced(game) -> None:
    """UE4SS v4 は Win64\\ue4ss\\Mods を読む。前の配置の残りがあっても、読まれるほうを入れ替えること。"""
    _, old_mods = game
    mods = old_mods.parent / "ue4ss" / "Mods"
    _install(old_mods, "0.0.1")
    _install(mods, "0.0.2")
    (mods.parent / "UE4SS.dll").write_bytes(b"")
    update_mod()
    main_lua = f"{MOD_NAME}/Scripts/main.lua"
    assert (mods / main_lua).read_text(encoding="utf-8") == _main_lua(VERSION)
    assert (old_mods / main_lua).read_text(encoding="utf-8") == _main_lua("0.0.1")


def test_same_version_is_left_alone(game) -> None:
    _, mods = game
    _install(mods, VERSION)
    update_mod()
    assert not (mods / f"{MOD_NAME}.bak").exists()


def test_nothing_is_installed_without_a_mod(game) -> None:
    """MOD を入れていない（セットアップしていない）ゲームフォルダには何も入れないこと。"""
    _, mods = game
    update_mod()
    assert not (mods / MOD_NAME).exists()


def test_game_not_found_does_nothing() -> None:
    update_mod()  # conftest で find_game は None。例外にならないこと


def test_translation_starts_before_ue4ss_is_updated(isolated, monkeypatch) -> None:
    """UE4SS は数MB あるので、取ってくるのを待たずに翻訳を始めること。"""
    updating, release = threading.Event(), threading.Event()
    log: list[str] = []

    def slow_update() -> None:
        updating.set()
        release.wait(5)
        log.append("UE4SS を更新した")

    def run_loop(self) -> None:
        assert updating.wait(5)
        log.append("翻訳を始めた")
        release.set()

    monkeypatch.setattr(drg_bridge, "update_ue4ss", slow_update)
    monkeypatch.setattr(drg_bridge.Bridge, "run_loop", run_loop)
    ini = isolated / "settings.ini"
    ini.write_text("DRGT_PROVIDER=deepl\nDEEPL_AUTH_KEY=dummy:fx\n", encoding="utf-8")
    assert drg_bridge.main(["--no-overlay", "--config", str(ini),
                            "--dir", str(isolated / "ipc")]) == 0
    assert log[0] == "翻訳を始めた"


def test_fake_does_not_touch_the_game_folder(isolated, monkeypatch) -> None:
    """--fake（開発用の試運転）では、本物のゲームフォルダの MOD も UE4SS も入れ替えないこと。"""
    touched: list[str] = []
    monkeypatch.setattr(drg_bridge, "update_mod", lambda: touched.append("MOD"))
    monkeypatch.setattr(drg_bridge, "update_ue4ss", lambda: touched.append("UE4SS"))
    monkeypatch.setattr(drg_bridge.Bridge, "run_loop", lambda self: None)
    assert drg_bridge.main(["--fake", "--no-overlay", "--dir", str(isolated / "ipc")]) == 0
    assert touched == []


def test_failed_copy_keeps_old_mod_and_warns(game, monkeypatch, caplog) -> None:
    game_dir, mods = game
    _install(mods, "0.0.1")

    def boom(*a, **k):
        raise OSError("locked")

    monkeypatch.setattr(setup_wizard.shutil, "copytree", boom)
    with caplog.at_level(logging.WARNING, logger="drgtl"):
        update_mod()
    assert setup_wizard.installed_mod_version(str(game_dir)) == "0.0.1"
    assert (mods / MOD_NAME / "enabled.txt").exists()
    assert any("locked" in r.getMessage() for r in caplog.records)
