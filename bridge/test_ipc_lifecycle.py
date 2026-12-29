"""bridge が起動・終了するとき、MOD が開いたままにしているファイルを正しく扱うことの回帰テスト。

MOD（ipc.lua）は通信用のファイルを開いたままにするので、Windows では bridge から消せない。

リポジトリルートから `python3 -m pytest bridge/test_ipc_lifecycle.py` で実行する。
"""

from __future__ import annotations

import os
import time

import pytest

from drg_bridge import Ipc


def test_start_ignores_the_heartbeat_of_the_last_session(tmp_path) -> None:
    """前回の game.alive が残っていても、起動しただけで「ゲームとつながった」とみなさないこと。"""
    (tmp_path / "game.alive").write_text(f"0.8.4 {int(time.time())}\n", encoding="utf-8")
    ipc = Ipc(str(tmp_path))
    assert not ipc.game_alive()
    ipc.cleanup()


def test_start_works_while_the_mod_keeps_the_files_open(tmp_path) -> None:
    """ゲームが先に動いていても、3つのファイルを空にでき、MOD は同じハンドルで続きを書けること。"""
    paths = [tmp_path / name for name in ("to_bridge.txt", "to_game.txt", "game.alive")]
    for path in paths:
        path.write_text("REQ\tleft over\n", encoding="utf-8")
    with open(paths[0], "ab", buffering=0) as to_bridge, open(paths[1], "rb", buffering=0), \
            open(paths[2], "r+b", buffering=0) as game_alive:
        ipc = Ipc(str(tmp_path))
        assert [path.stat().st_size for path in paths] == [0, 0, 0]
        assert not ipc.game_alive()

        to_bridge.write(b"HELLO\t0.8.4\n")
        game_alive.seek(0)
        game_alive.write(f"0.8.4 {int(time.time())}\n".encode())
        assert ipc.read_lines() == [["HELLO", "0.8.4"]]
        assert ipc.game_alive()
    ipc.cleanup()


@pytest.mark.parametrize("age, alive", [(1, True), (45, True), (90, False)])
def test_loading_is_not_taken_as_a_lost_game(tmp_path, age, alive) -> None:
    """UE4SS v4 では、ゲームの読み込み中は game.alive が更新されない。切れたと早合点しないこと。"""
    ipc = Ipc(str(tmp_path))
    (tmp_path / "game.alive").write_text(f"0.8.4 {int(time.time()) - age}\n", encoding="utf-8")
    assert ipc.game_alive() is alive
    ipc.cleanup()


def test_cleanup_removes_the_heartbeat(tmp_path) -> None:
    ipc = Ipc(str(tmp_path))
    ipc.heartbeat()
    ipc.cleanup()
    assert not (tmp_path / "bridge.alive").exists()


def test_cleanup_says_it_stopped_even_if_the_heartbeat_cannot_be_removed(tmp_path,
                                                                       monkeypatch) -> None:
    """bridge.alive を消せなくても、時刻が 0 になって MOD がすぐ切断に気づけること。

    時刻が残ったままだと、MOD は止まった bridge を約10秒のあいだ生きているとみなす。
    """
    def in_use(path):
        raise PermissionError(13, "The process cannot access the file", path)

    ipc = Ipc(str(tmp_path))
    ipc.heartbeat()
    monkeypatch.setattr(os, "remove", in_use)
    ipc.cleanup()
    assert (tmp_path / "bridge.alive").read_text(encoding="utf-8").split()[-1] == "0"
