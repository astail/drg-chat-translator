"""UE4SS の zip を展開する前に SHA-256 を照合することの回帰テスト。

リポジトリルートから `python3 -m pytest bridge/test_ue4ss_download.py` で実行する。
"""

from __future__ import annotations

import pytest

import setup_wizard


@pytest.fixture(autouse=True)
def say_yes(monkeypatch) -> None:
    """導入するかの質問には「はい」と答える。"""
    monkeypatch.setattr(setup_wizard, "ask_yes", lambda *a, **k: True)


def test_pinned_hashes_are_well_formed() -> None:
    """照合に使う値が SHA-256 の形をしていること（書き間違いの防止）。

    install.ps1 の値と一致しているかは test_release_consistency.py が、本物の zip と DLL に
    合っているかは test_ue4ss_real_zip.py が見ている。
    """
    for digest in (setup_wizard.UE4SS_SHA256, *setup_wizard.UE4SS_OLD_DLLS):
        assert len(digest) == 64
        assert digest == f"{int(digest, 16):064x}"  # hexdigest() と同じ小文字


def test_mismatch_is_not_extracted(empty_game, win64, serve_ue4ss) -> None:
    """SHA-256 が一致しない zip は展開せずに止めること。"""
    serve_ue4ss(trusted=False)
    assert setup_wizard.install_ue4ss(empty_game) is False
    assert [p.name for p in win64.iterdir()] == [setup_wizard.GAME_EXE]


def test_match_is_extracted(empty_game, win64, serve_ue4ss) -> None:
    """SHA-256 が一致すれば展開すること。"""
    urls = serve_ue4ss()
    assert setup_wizard.install_ue4ss(empty_game) is True
    assert (win64 / "dwmapi.dll").exists()
    assert (win64 / "ue4ss" / "UE4SS.dll").exists()
    assert urls == [setup_wizard.UE4SS_URL]
