"""同じ文が続けて届いたとき、翻訳 API を1回しか呼ばないことを確かめる。

リポジトリルートから `python3 -m pytest bridge/test_same_text_at_once.py` で実行する。
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from translate import Cache, Glossary, Provider, TranslationError, Translator


class SlowProvider(Provider):
    """返事に少し時間のかかる翻訳 API。呼ばれた文を控える。"""

    def __init__(self, fail: bool = False) -> None:
        super().__init__({})
        self.fail = fail
        self.calls: list[str] = []

    def translate(self, text, source, target):
        self.calls.append(text)
        time.sleep(0.2)
        if self.fail:
            raise TranslationError("down")
        return f"[{target}]{text}", "en"

    def translate_multi(self, text, source, targets):
        self.calls.append(text)
        time.sleep(0.2)
        if self.fail:
            raise TranslationError("down")
        return {target: f"[{target}]{text}" for target in targets}


def at_once(tmp_path, provider, texts, multi=False, cache=True):
    """texts を同時に訳す。結果（失敗は例外）のリストを返す。"""
    tr = Translator(provider, Cache(str(tmp_path / "c.json"), enabled=cache), Glossary(None))
    gate = threading.Barrier(len(texts))

    def run(text):
        gate.wait(5)
        try:
            return (tr.translate_multi(text, None, ["ja", "ko"]) if multi
                    else tr.translate(text, None, "ja")[0])
        except TranslationError as exc:
            return exc

    with ThreadPoolExecutor(len(texts)) as pool:
        results = list(pool.map(run, texts))
    assert tr._flights == {}
    return results


@pytest.mark.parametrize("multi", [False, True])
def test_same_text_calls_the_api_once(tmp_path, multi) -> None:
    provider = SlowProvider()
    results = at_once(tmp_path, provider, ["buy a beer"] * 4, multi)
    expected = {"ja": "[ja]buy a beer", "ko": "[ko]buy a beer"} if multi else "[ja]buy a beer"
    assert results == [expected] * 4
    assert provider.calls == ["buy a beer"]


def test_failure_is_shared_with_those_waiting(tmp_path) -> None:
    provider = SlowProvider(fail=True)
    results = at_once(tmp_path, provider, ["buy a beer"] * 4)
    assert [str(r) for r in results] == ["down"] * 4
    assert provider.calls == ["buy a beer"]


def test_different_texts_do_not_wait_for_each_other(tmp_path) -> None:
    provider = SlowProvider()
    active, peak, lock = 0, 0, threading.Lock()
    real = provider.translate

    def counted(*args):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            return real(*args)
        finally:
            with lock:
                active -= 1

    provider.translate = counted
    at_once(tmp_path, provider, ["need ammo", "need nitra"])
    assert peak == 2


def test_missing_language_is_not_asked_again_by_those_waiting(tmp_path) -> None:
    """訳の一部が返らないとキャッシュに載らないが、待っていた分が頼み直さないこと。"""
    provider = SlowProvider()
    real = provider.translate_multi
    provider.translate_multi = lambda *args: {"ja": real(*args)["ja"]}
    results = at_once(tmp_path, provider, ["buy a beer"] * 4, multi=True)
    assert results == [{"ja": "[ja]buy a beer"}] * 4
    assert provider.calls == ["buy a beer"]


def test_cached_language_does_not_wait_for_another(tmp_path) -> None:
    """同じ文のほかの言語を頼んでいる最中でも、キャッシュにある訳はすぐ返すこと。"""
    provider = SlowProvider()
    tr = Translator(provider, Cache(str(tmp_path / "c.json")), Glossary(None))
    tr.translate("hi", None, "ja")
    asked, release = threading.Event(), threading.Event()

    def blocked(text, source, target):
        asked.set()
        release.wait(5)
        return "안녕", "en"

    provider.translate = blocked
    with ThreadPoolExecutor(2) as pool:
        korean = pool.submit(tr.translate, "hi", None, "ko")
        try:
            assert asked.wait(5)
            assert pool.submit(tr.translate, "hi", None, "ja").result(2)[0] == "[ja]hi"
        finally:
            release.set()
        assert korean.result(5)[0] == "안녕"


def test_shared_even_without_the_cache(tmp_path) -> None:
    provider = SlowProvider()
    at_once(tmp_path, provider, ["buy a beer"] * 3, cache=False)
    assert provider.calls == ["buy a beer"]
