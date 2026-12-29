"""同じ発言が立て続けに届いたときに、2通目以降を捨てることを確かめる。

リポジトリルートから `python3 -m pytest bridge/test_repeated_incoming.py` で実行する。
"""

from __future__ import annotations

import pytest

import drg_bridge


@pytest.fixture
def clock(monkeypatch) -> list[float]:
    now = [1000.0]
    monkeypatch.setattr(drg_bridge.time, "monotonic", lambda: now[0])
    return now


def send(b, req_id: int, sender: str = "Karl", text: str = "buy a beer") -> None:
    b.handle(["REQ", str(req_id), "in", sender, text])


def translated_ids(b, read_out) -> set[str]:
    """訳が返った要求の番号。捨てた要求にも、空の返事は返っている。"""
    b.pool.shutdown(wait=True)
    rows = [r for r in read_out(b) if r[0] == "RES"]
    return {r[1] for r in rows if r[4]}


def answered_ids(b, read_out) -> set[str]:
    return {r[1] for r in read_out(b) if r[0] == "RES"}


def test_repeat_is_answered_empty_without_translating(bridge, read_out, clock) -> None:
    send(bridge, 1)
    send(bridge, 2)
    assert translated_ids(bridge, read_out) == {"1"}
    assert answered_ids(bridge, read_out) == {"1", "2"}


def test_other_lines_in_between_do_not_break_the_run(bridge, read_out, clock) -> None:
    send(bridge, 1)
    send(bridge, 2, text="need ammo")
    send(bridge, 3)
    assert translated_ids(bridge, read_out) == {"1", "2"}


def test_window_is_counted_from_the_last_repeat(bridge, read_out, clock) -> None:
    send(bridge, 1)
    clock[0] += 8
    send(bridge, 2)
    clock[0] += 8
    send(bridge, 3)
    clock[0] += 11
    send(bridge, 4)
    assert translated_ids(bridge, read_out) == {"1", "4"}


def test_same_words_from_another_dwarf_are_translated(bridge, read_out, clock) -> None:
    send(bridge, 1, sender="Karl")
    send(bridge, 2, sender="Bosco")
    assert translated_ids(bridge, read_out) == {"1", "2"}


def test_zero_turns_it_off(make_bridge, fake_cfg, read_out, clock) -> None:
    fake_cfg["incoming"]["repeat_window_sec"] = 0
    b = make_bridge()
    send(b, 1)
    send(b, 2)
    assert translated_ids(b, read_out) == {"1", "2"}


def test_window_can_be_set_in_settings(clean_env) -> None:
    clean_env(DRGT_INCOMING_REPEAT_WINDOW_SEC="30")
    assert drg_bridge.build_config()["incoming"]["repeat_window_sec"] == 30.0
