"""ゲームの用語の表（プロンプトと用語集）の回帰テスト。

リポジトリルートから `python3 -m pytest bridge/test_game_terms.py` で実行する。
"""

from __future__ import annotations

import os
import re

import pytest

import translate
from translate import ClaudeProvider, Glossary, OpenAIProvider

GLOSSARY = Glossary(os.path.join(os.path.dirname(os.path.abspath(__file__)), "glossary.json"))


def _names(table: str) -> dict[str, str]:
    """「a / b=名前, c=名前」を {"a": 名前, "b": 名前, "c": 名前} にする。"""
    names: dict[str, str] = {}
    for item in re.split(r",\s*", table.strip()):
        words, name = item.split("=")
        names.update(dict.fromkeys(words.split(" / "), name))
    return names


def _japanese_names() -> dict[str, str]:
    """GAME_CONTEXT の日本語の表。`Minerals:` などの見出しごとの行を1つにまとめて読む。"""
    table = translate.GAME_CONTEXT.split("\nMinerals: ")[1].split("\n\n")[0]
    return _names(re.sub(r"\s+", " ", re.sub(r"\n[A-Z][\w ]*: ", ", ", table)))


def test_prompt_and_glossary_use_the_same_names() -> None:
    """同じ語の日本語の名前が、プロンプトの表と用語集で食い違わないこと。"""
    differ = {word for word, name in _japanese_names().items()
              if name not in (GLOSSARY.lookup_incoming(word, "ja") or name)}
    assert differ == {"swarm"}  # 用語集では、敵襲の知らせとして「大群だ！」にしている


@pytest.mark.parametrize(("text", "shown"), [
    ("Kadoc Inker!", "カドックインカーだ！"),
    ("INKER!!", "カドックインカーだ！"),
    ("memory core", "メモリーコア"),
    ("Mainframe Module", "メインフレームモジュール"),
    ("main frame module", "メインフレームモジュール"),
    ("mainframe", "メインフレームモジュール"),
])
def test_season_07_callouts_are_in_the_glossary(text, shown) -> None:
    """Season 07 の敵やアイテムの名前だけの発言は、API を呼ばずに用語集の訳になること。"""
    assert GLOSSARY.lookup_incoming(text, "ja") == shown


@pytest.mark.parametrize("provider", [ClaudeProvider, OpenAIProvider])
@pytest.mark.parametrize("targets", [
    ["ja"], ["en"], ["ko"], ["zh-tw"], ["ja", "ru"], ["en", "ko", "zh"],
])
def test_season_terms_are_sent_only_for_the_languages_asked(provider, targets) -> None:
    """日本語のほかの名前は、その言語に訳すときだけ送ること（使わない分の料金をかけない）。"""
    prompt = provider({}).system_prompt(None, targets, len(targets) > 1)
    sent = [code for code, terms in translate.SEASON_TERMS.items() if terms in prompt]
    assert sorted(sent) == sorted(set(targets) - {"ja", "en"})


def test_season_terms_list_the_same_words_in_every_language() -> None:
    """どの言語の表にも同じ語があり、日本語の表にもあること（書き漏らしを見つける）。"""
    words = {code: set(_names(terms)) for code, terms in translate.SEASON_TERMS.items()}
    assert set(words) == {"ko", "zh", "zh-tw", "ru"}
    assert all(w == words["ko"] for w in words.values())
    assert words["ko"] <= set(_japanese_names())


@pytest.mark.parametrize("code", list(translate.SEASON_TERMS))
def test_changing_a_season_term_renews_the_cache(monkeypatch, code) -> None:
    """用語の表を直したら、直す前の訳をキャッシュから出さないこと。"""
    before = ClaudeProvider({}).cache_scope()
    monkeypatch.setitem(translate.SEASON_TERMS, code, "memory core=x")
    assert ClaudeProvider({}).cache_scope() != before
