"""LLM プロバイダの応答の扱いと、翻訳のまとめ方のテスト（APIキー不要）。

以前は使い捨てのスタブで確かめていた内容を、再現できる形にしたもの。
リポジトリルートから `python3 -m pytest bridge/test_llm_logic.py` で実行する。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from translate import (
    Cache,
    ClaudeProvider,
    Glossary,
    LLMProvider,
    TranslationError,
    Translator,
)


class FakeLLM(LLMProvider):
    """_complete の返事を決め打ちにした LLM。呼ばれた回数と頼まれた言語を覚える。"""

    name = "fake"

    def __init__(self, reply=None):
        super().__init__({"model": "m"})
        self.reply = reply
        self.calls: list[list[str] | None] = []

    def _complete(self, system, user, json_targets):
        self.calls.append(json_targets)
        if self.reply is not None:
            return self.reply
        if json_targets is None:
            return f"<one>{user}"
        return json.dumps({t: f"<{t}>{user}" for t in json_targets})


def test_many_languages_in_one_call() -> None:
    """複数の言語への訳は、1回の呼び出しにまとめること。"""
    p = FakeLLM()
    out = p.translate_multi("hello", None, ["ja", "ko", "zh"])
    assert len(p.calls) == 1
    assert out == {"ja": "<ja>hello", "ko": "<ko>hello", "zh": "<zh>hello"}


def test_json_in_code_fence_is_parsed() -> None:
    """```json のフェンスで囲まれた応答も読めること。"""
    p = FakeLLM('```json\n{"ja": "やあ", "en": " hi "}\n```')
    assert p.translate_multi("hey", None, ["ja", "en"]) == {"ja": "やあ", "en": "hi"}


@pytest.mark.parametrize("raw, clean", [
    ('"hi"', "hi"), ("「こんにちは」", "こんにちは"), ("『やあ』", "やあ"),
    ('"unclosed', '"unclosed'), ("  plain  ", "plain"),
])
def test_quotes_are_stripped(raw, clean) -> None:
    """訳の前後に付いてきた引用符だけを外すこと（片側だけなら外さない）。"""
    assert LLMProvider._clean(raw) == clean


def test_missing_language_is_left_out() -> None:
    """応答に無い言語・空の値は、結果に含めないこと。"""
    p = FakeLLM('{"ja": "やあ", "ko": "  "}')
    assert p.translate_multi("hey", None, ["ja", "ko", "zh"]) == {"ja": "やあ"}


@pytest.mark.parametrize("reply", ["not json at all", "[1, 2, 3]"])
def test_broken_reply_is_an_error(reply) -> None:
    """JSON でない・オブジェクトでない応答は TranslationError にすること。"""
    with pytest.raises(TranslationError):
        FakeLLM(reply).translate_multi("hey", None, ["ja", "ko"])


def test_cached_languages_are_not_asked_again(tmp_path) -> None:
    """キャッシュ済みの言語は問い合わせず、足りない言語だけを頼むこと。"""
    p = FakeLLM()
    tr = Translator(p, Cache(str(tmp_path / "c.json")), Glossary(None))
    tr.translate_multi("hello", None, ["ja", "ko"])
    out = tr.translate_multi("hello", None, ["ja", "ko", "zh"])
    # 2回目は zh だけを頼む（1言語なので JSON ではない単発の呼び出しになる）
    assert p.calls == [["ja", "ko"], None]
    assert out == {"ja": "<ja>hello", "ko": "<ko>hello", "zh": "<one>hello"}


def _claude_with(resp, model: str = "claude-haiku-4-5",
                 asked: list[dict] | None = None) -> ClaudeProvider:
    p = ClaudeProvider({"model": model, "api_key": "sk-test"})

    def create(**kwargs):
        if asked is not None:
            asked.append(kwargs)
        return resp

    p._client = SimpleNamespace(messages=SimpleNamespace(create=create),
                                beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    return p


def test_claude_refusal_is_an_error() -> None:
    """翻訳を断られたら（stop_reason=refusal）、訳が空のまま進まずエラーにすること。"""
    resp = SimpleNamespace(stop_reason="refusal", stop_details=SimpleNamespace(category="cyber"),
                           content=[])
    with pytest.raises(TranslationError):
        _claude_with(resp).translate("hello", None, "ja")


@pytest.mark.parametrize("model, text", [
    ("claude-haiku-4-5", "気をつけろ、大"),            # 1言語はただの文で返るモデル
    ("claude-opus-5-6", '{"ja": "気をつけろ、大群"}'),  # JSON としては読めてしまうとき
    ("claude-opus-5-6", ""),                       # 思考だけで上限に届いたとき
])
@pytest.mark.parametrize("reason", ["max_tokens", "schema_enforcement_failed"])
def test_unfinished_reply_is_an_error_and_is_not_cached(tmp_path, reason, model, text) -> None:
    """途中で止まった応答は、エラーにして、切れた訳をキャッシュに残さないこと。"""
    resp = SimpleNamespace(stop_reason=reason, stop_details=None,
                           content=[SimpleNamespace(type="text", text=text)])
    cache = Cache(str(tmp_path / "c.json"))
    tr = Translator(_claude_with(resp, model), cache, Glossary(None))
    with pytest.raises(TranslationError) as single:
        tr.translate("watch out, swarm incoming", None, "ja")
    with pytest.raises(TranslationError):
        tr.translate_multi("watch out, swarm incoming", None, ["ja", "ko"])
    assert cache.get(tr.scope, "watch out, swarm incoming", "auto", "ja") is None
    # 上限で切れたときは、どの設定を直せばよいかを出す
    assert ("DRGT_CLAUDE_MAX_TOKENS" in str(single.value)) is (reason == "max_tokens")


def test_claude_text_blocks_are_joined() -> None:
    resp = SimpleNamespace(stop_reason="end_turn", stop_details=None,
                           content=[SimpleNamespace(type="text", text="こん"),
                                    SimpleNamespace(type="text", text="にちは")])
    assert _claude_with(resp).translate("hello", None, "ja")[0] == "こんにちは"


@pytest.mark.parametrize("model", [
    "claude-haiku-5-5", "claude-sonnet-5", "claude-opus-4-8", "claude-opus-5-6",
    "claude-some-future-model",
])
def test_one_language_is_also_asked_in_json(model) -> None:
    """旧世代のほかには1言語でも JSON で頼み、補足の文がチャットに出ないようにすること。"""
    asked: list[dict] = []
    resp = SimpleNamespace(stop_reason="end_turn", stop_details=None,
                           content=[SimpleNamespace(type="thinking", thinking=""),
                                    SimpleNamespace(type="text", text='{"ja": "こんにちは"}')])
    p = _claude_with(resp, model, asked)
    assert p.translate("hello", None, "ja") == ("こんにちは", "en")
    assert asked[0]["output_config"]["format"]["type"] == "json_schema"


def test_haiku_4_5_is_asked_for_plain_text_for_one_language() -> None:
    """旧世代には、1言語なら今までどおりただの文で頼むこと。"""
    asked: list[dict] = []
    resp = SimpleNamespace(stop_reason="end_turn", stop_details=None,
                           content=[SimpleNamespace(type="text", text="こんにちは")])
    p = _claude_with(resp, "claude-haiku-4-5", asked)
    assert p.translate("hello", None, "ja") == ("こんにちは", "en")
    assert "output_config" not in asked[0]
