# DRG Chat Translator (DCT)

**日本語** | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh.md) | [繁體中文](README.zh-TW.md) | [Русский](README.ru.md)

Deep Rock Galactic のチャットを自動翻訳する MOD です。

*Ghost Ship Games とは無関係の非公式ファンプロジェクトです。*

| できること | ホスト（マルチ） | ホスト（ソロ） | クライアント |
|---|:---:|:---:|:---:|
| **受信** — 同僚ドワーフのチャットを自分の言語に翻訳してチャット欄へ表示 | 〇 | 〇 | 〇 |
| **送信** — 自分の発言を他の言語に翻訳して送信 | 〇 | 〇 | 〇 |
| **中継** — 同僚ドワーフの発言の訳を全員のチャットに流す | 〇 | × | × |

「ホスト」は自分が部屋を立てた側、「クライアント」は他の人の部屋に参加した側です。

既定では、英語・韓国語・中国語などの発言を **日本語** にし、日本語で打った発言を
**英語・韓国語・中国語（簡体字）** にします。どの言語からどの言語へ訳すかは
設定ファイル（`settings.ini`）で変えられるので、英語で打った発言を日本語や韓国語に訳すこともできます
（[言語を変える](#言語を変える)）。

```
Karl: watch out, swarm incoming
[訳] Karl: 気をつけろ、大群がやってくる

（自分が「回復お願いします」と打つと）
You: 回復お願いします
You: Please heal me / 회복 부탁드립니다 / 请帮我治疗一下
```

ゲームに入れる MOD（UE4SS という MOD 用の外部ツールの上で動きます）と、
翻訳サービスを呼び出す常駐プログラム（`DRGTranslate.exe`）の2つで動きます。

> Ghost Ship Games とは無関係の非公式なファンプロジェクトです。MIT License。
> 詳細は[ライセンス](#ライセンス)を参照してください。

ソースから動かす方法・exe のビルド・内部の仕組みは [開発者向けガイド](docs/DEVELOPMENT.md) にまとめています。

---

## 始める前に：翻訳サービスの APIキーを用意する

翻訳は外部の翻訳サービスに任せています。**使い始める前に、次のどれか1つに登録して
「APIキー」を発行しておいてください。** APIキーは、そのサービスをこのアプリから使うための
合言葉のような文字列で、初めて `DRGTranslate.exe` を起動したときに出る質問の中で貼り付けます。
先に用意しておかないと、その途中で止まってしまいます。

| サービス | 特徴 | 料金 | 登録・APIキーの発行 |
|---|---|---|---|
| **DeepL**（既定） | 機械翻訳としては最も自然 | 無料のお試し枠あり。使い切ったら有料プラン | https://www.deepl.com/pro-api |
| **Claude**（Anthropic） | スラング・略語・誤字に強い。`bulk inc` `res me` を文脈で訳せる | 使った分だけ支払う従量課金。既定の Claude Haiku 4.5 なら、**1000回翻訳して約 $1.7** | https://platform.claude.com/settings/keys |
| **OpenAI** | スラング・略語・誤字に強い。`bulk inc` `res me` を文脈で訳せる | 使った分だけ支払う従量課金。既定の gpt-4o-mini なら、**1000回翻訳して約 $0.1〜0.2** | https://platform.openai.com/api-keys |

普通の会話が中心なら DeepL で十分です。略語やタイプミスの多い野良マルチで精度を上げたいなら
Claude か OpenAI を選んでください。`Rock and Stone` のような定型句は用語集で処理されるので、
どのサービスでも同じ訳になります。

- 料金や無料枠の条件は変わることがあります。登録する前に各サービスの料金ページを確認してください。
- **APIキーは人に教えないでください。** 他人に使われると、その分の料金を請求されます。

---

## 導入

[**Releases**](https://github.com/astail/drg-chat-translator/releases) から
`DRGTranslate-vX.Y.Z-win64.zip` をダウンロードして展開してください。
中身は次の4つです。

```
DRGTranslate.exe      これだけで動きます
settings.example.ini  設定ファイルの見本（全項目の説明つき。英語）
README.txt            かんたんな手引き
LICENSE               ライセンス（MIT）
```

**`DRGTranslate.exe` をダブルクリックするだけ**です。ほかにインストールするものは、ふつうは
ありません（Visual C++ ランタイムが古い PC では、その更新をお願いします）。用意するものは
**翻訳サービスのAPIキーだけ**です（[始める前に](#始める前に翻訳サービスの-apiキーを用意する)）。

初回起動時に、次を順番に案内します。**最初に言語を聞き、そのあとの案内は選んだ言語で出ます。**

```
[1] 言語を選んでください / Choose your language
      この画面の案内と、他の人の発言の訳がこの言語になります。
      These questions and the chat you read are shown in this language.
      1) 日本語 (ja)
      2) English (en)
      3) 한국어 (ko)
      4) 简体中文 (zh)
      5) 繁體中文 (zh-tw)
      6) Русский (ru)
    番号 / number [1]:
    OK  日本語 にします（受信→ja / 送信→en,ko,zh）
[2] Deep Rock Galactic を探しています
    OK  G:\SteamLibrary\steamapps\common\Deep Rock Galactic
[3] UE4SS を確認しています
    !!  UE4SS が入っていません。MOD の動作に必要です。
    ダウンロード中...
    OK  導入しました: ...\FSD\Binaries\Win64
[4] MOD をコピーしています
    OK  ...\Mods\DRGTranslate
    OK  mods.txt に登録しました（DRGTranslate : 1）
[5] 翻訳サービスを選んでください
      1) DeepL    機械翻訳。無料のお試し枠あり
      2) OpenAI   スラングや誤字に強い。従量課金
      3) Claude   スラングや誤字に強い。従量課金。既定は最安の Haiku
    番号 [1]:
    APIキーを貼り付けてください（空欄で中止）:
[6] 翻訳を1回試します
      watch out, swarm incoming
        → 気をつけろ、大群がやってくる
    OK  翻訳できました
```

ここで選んだ言語は `settings.ini` の `DRGT_UI_LANG` に残り、2回目以降の起動でも使われます
（黒い窓に出るメッセージもその言語になります）。

設定が終わるとそのまま翻訳プロセスが常駐するので、窓を開いたままゲームを起動してください。

答えた内容は exe と同じフォルダの `settings.ini` に保存されます。2回目以降は `settings.ini` が
あるので、この質問は出ずにすぐ常駐状態になります。

**言語・ゲームの場所・APIキーを選び直したいときや、MOD を入れ直したいとき**は、
exe と同じフォルダにある `settings.ini` を削除してから `DRGTranslate.exe` を起動してください。
上の `[1]`〜`[6]` の質問がもう一度出ます
（APIキーも入れ直しになるので、手元に用意しておいてください）。

### 新しい版にするとき

1. ゲームを終了します。
2. 新しい版の zip をダウンロードして展開します。
3. 前の版のフォルダにある `settings.ini` を、新しい版のフォルダにコピーします。
4. 新しい版の `DRGTranslate.exe` を起動します。

起動したときに、ゲームフォルダの MOD が古ければ、自動で新しい版に入れ替わります
（黒い窓に「ゲームフォルダの MOD を 0.8.1 から 0.8.2 に更新しました」のように出ます）。
前の MOD は `Mods\DRGTranslate.bak` に残ります。ゲームを起動したまま入れ替えた場合は、
ゲームを終了してもう一度起動すると新しい MOD が読み込まれます。

ゲームの場所を自分で入力した場合など、ゲームフォルダが見つからないと自動では入れ替わりません。
そのときは黒い窓の案内のとおり、ゲームを終了し、`settings.ini` を削除してから
`DRGTranslate.exe` を起動し直してください。

**UE4SS（MOD を動かしている外部ツール）も、v4.0.0 より古ければ自動で更新します。** v0.8.4 以前の
DRGTranslate が入れた v3.0.1 がこれに当たります。`DRGTranslate.exe` を起動すると、公式リリースから
取得して入れ替え、黒い窓に「UE4SS を v4.0.0 に更新しました」と出ます。ゲームを起動中なら、次に起動した
ときから使われます。入れ替えるのは `UE4SS.dll` だけで（前のものは `UE4SS.dll.bak` として残します）、
ほかの MOD や設定はそのままです。Visual C++ ランタイムが古い PC では更新できないので、黒い窓の案内に
従って新しいものを入れてください（それまでは前の版のまま動きます）。

ただし、ほかの MOD が v4.0.0 に対応していないと、ゲームが落ちたり、その MOD が動かなくなったり
することがあります（C++ で作られた MOD は、UE4SS の版に合わせた作り直しが必要です）。その MOD の
新しい版を入れてください。どうしても v3.0.1 に戻すときは、ゲームを終了して `UE4SS.dll` を消し、
`UE4SS.dll.bak` を `UE4SS.dll` という名前に戻してください。DRGTranslate も v0.8.4 を使ってください
（新しい DRGTranslate は、起動するたびに更新します）。

> **ウイルス対策ソフトの警告について**
>
> この exe は署名していないため、Windows Defender や一部のセキュリティソフトが
> 警告を出すことがあります。PyInstaller で作った未署名の exe に共通して起きる
> 誤検知で、中身はこのリポジトリのソースそのものです。
> 気になる場合は exe を使わずソースから動かすこともできます
> （[開発者向けガイド](docs/DEVELOPMENT.md#ソースから使う)）。

`settings.ini`（設定とAPIキー）と `cache.json` は **exe と同じフォルダ**に作られます。
書き込める場所に置いてください（`Program Files` の中などは避けてください）。

### やめるとき

1. ゲームと `DRGTranslate.exe` を終了します。
2. ゲームフォルダの `FSD\Binaries\Win64` にある `dwmapi.dll` を消します。UE4SS が読み込まれなくなり、素の
   ゲームに戻ります。ほかの MOD も UE4SS で動かしているときは、これは残し、`Mods` フォルダ
   （`Win64\ue4ss\Mods` か `Win64\Mods`）の中の `DRGTranslate` と `DRGTranslate.bak` だけを消してください。
3. `DRGTranslate.exe` のあるフォルダと、`%APPDATA%\DRGTranslate` を消します
   （`settings.ini` には API キーが入っています）。

残った UE4SS のファイルは、そのままでも何もしません。消してもかまいません。`Win64` の `ue4ss` フォルダか、
v3.0.1 から更新した場合は `Win64` 直下の `UE4SS.dll`・`UE4SS.dll.bak`・`UE4SS-settings.ini`・`UE4SS.log`・`Mods` です。

---

## 使い方

1. **`DRGTranslate.exe` を起動**（黒い窓が出ます。閉じないでください）
2. **Deep Rock Galactic を起動**
3. 普段どおりチャットするだけです

設定に不足があると、黒い窓の起動直後に警告が出ます。

```
provider=openai / 受信→ja / 送信→en,ko,zh
==============================================================
翻訳できる状態になっていません:
  settings.ini に OPENAI_API_KEY を設定してください（https://platform.openai.com/api-keys）
==============================================================
```

**この警告が出ていなければ、そのままゲームを起動して大丈夫です。**

| 操作 | 動作 |
|---|---|
| 同僚ドワーフが英語/韓国語/中国語で発言 | 日本語訳が次の行に出る |
| 自分が日本語で発言 | 英語・韓国語・中国語に翻訳されて送信される |
| 自分が日本語以外で発言 | そのまま送信（翻訳しない） |
| `/` `!` `.` で始まる発言 | 翻訳しない（コマンド用） |
| **自分がホストのとき** | 同僚ドワーフの発言の訳を全員のチャットにも流す（[下記](#自分がホストのときの中継)） |
| **F9** | 翻訳のON/OFF切り替え（OFF にすると中継の順番待ちも捨てます）<br>切り替えたことは `[DRGTranslate] Translation OFF` として画面に出ます（ゲームの言語を日本語以外にしている人でも読めるよう、ゲーム内に出す文字は英数字にしています）。同僚ドワーフがいるホストのときだけは出せないので、黒い窓に出します |

言語は既定の設定の場合です。[言語を変える](#言語を変える)と、この表の「日本語」がその言語に変わります。

> **ゲームの言語を「日本語」にしておいてください。**
> 日本語フォントが読み込まれていないと、翻訳文が豆腐（□□□）になります。

### 自分の発言の送られ方

翻訳はネットワーク越しなので、Enter を押した瞬間には結果が間に合いません。
そこで **打った日本語をそのまま送り、翻訳が届いたら2通目として送る**形にしています。

```
You: 回復お願いします
You: Please heal me / 회복 부탁드립니다 / 请帮我治疗一下
```

原文が残るので、同僚ドワーフに日本語がわかる人がいればそのまま読めます。誤訳があったときも
元が何だったか分かります。

### 自分がホストのときの中継

MOD を入れているのは自分だけなので、ふつうは訳文が見えるのも自分だけです。
**ホスト（マルチ）のときだけ**は、同僚ドワーフの発言の訳を
全員のチャットに流せます。MOD を持っていない同僚ドワーフどうしでも会話が通じるようになります。

発言者の言語は除いて訳し、**全部の言語をまとめて1行**で流します
（自分の発言を訳して送るときと同じ形です）。言語の目印は付けません。

```
Karl: watch out, swarm incoming          ← 英語の発言
You: Karl: 気をつけろ、大群が来るぞ / 조심해, 무리가 온다 / 小心，虫群来了
```

行頭の `Karl:` は「誰の発言の訳か」を示すものです（中継はホストの名前で
送られるため、これが無いと誰の発言だったのか分からなくなります）。

| 発言者の言語 | 流す訳 |
|---|---|
| 英語 | 日本語・韓国語・中国語 |
| 韓国語 | 日本語・英語・中国語 |
| 中国語 | 日本語・英語・韓国語 |
| 日本語 | 英語・韓国語・中国語 |
| それ以外（ロシア語など） | 日本語・英語・韓国語・中国語 |

日本語の発言も中継します。自分の画面には訳を出しませんが
（自分の言語の発言は既定で訳しません。読めるものを二重に出しても邪魔なため）、
他の言語で話す同僚ドワーフには届けます。日本語で話す同僚ドワーフが MOD を
持っていなくても、その発言が外国語で話す同僚ドワーフに伝わります。

- **ホスト（ソロ）のときとクライアントのときは中継しません。** ソロでは読む相手がいないので、
  訳は日本語だけ作って自分の画面に出します。クライアントでは、他のドワーフが立てた部屋の
  チャットを勝手に埋めることはありません。
- 翻訳は受信ぶんと同じ **1回の API 呼び出しにまとめられます**（訳す言語は増えます）。
- `Rock and Stone!` のように訳しても原文と変わらない発言は流しません。
- 止めるときは `settings.ini` に `DRGT_RELAY_ENABLED=false` を書いてください。
  流す言語や書式も `settings.ini` の `DRGT_RELAY_*` で変えられます。
- 長すぎてゲーム側で切られる場合は、`DRGT_RELAY_MAX_LINE_CHARS=200` のように
  書くと、その文字数で行を分けて流します（既定の `0` は分けません）。

> チャットの流量は確実に増えます。少人数の身内部屋なら快適ですが、
> 野良で会話が多いときは `DRGT_RELAY_TARGETS=ja,en` のように絞るのがおすすめです。
> **`ja` は残してください。** ホスト（マルチ）では自分が読む訳もこの行から読むので、
> `ja` を外すと自分の画面にも訳が出なくなります。

---

## 設定

### `settings.ini` — 翻訳まわり

exe と同じフォルダにある **`settings.ini`** をダブルクリックすると、メモ帳で開きます
（初めて `DRGTranslate.exe` を起動したときに作られます）。書き換えて保存したら、`DRGTranslate.exe` を起動し直してください。
ファイルの拡張子を表示していない PC では、`settings` と表示されます。

**すべての項目が既定値つきでコメントアウトされています。**
変えたい行の先頭の `#` を外すだけです。
（ファイル内の説明は、どの言語の人でも読めるように英語で書いてあります。）

```ini
# Which translation service to use: deepl / claude / openai
DRGT_PROVIDER=openai

# OpenAI  https://platform.openai.com/api-keys
OPENAI_API_KEY=sk-...

# Target languages (comma separated). Use just en if English is enough
#DRGT_OUTGOING_TARGETS=en,ko,zh
```

主な項目は次のとおりです。全項目の説明は `settings.ini` の中に書いてあります。

| キー | 説明 |
|---|---|
| `DRGT_UI_LANG` | 初めて起動したときの質問と、黒い窓のメッセージの言語。`ja` / `en` / `ko` / `zh` / `zh-tw` / `ru`。未設定なら `DRGT_INCOMING_TARGET` と同じ言語 |
| `DRGT_PROVIDER` | `deepl` / `claude` / `openai` |
| `DEEPL_AUTH_KEY`<br>`ANTHROPIC_API_KEY`<br>`OPENAI_API_KEY` | APIキー。使うサービスのものだけでOK |
| `DRGT_INCOMING_TARGET` | 受信した発言を何語に訳すか。既定 `ja` |
| `DRGT_OUTGOING_SOURCE` | 何語で打った発言を翻訳するか。既定 `ja`（それ以外の言語の発言はそのまま送る） |
| `DRGT_OUTGOING_TARGETS` | 送信時の翻訳先。既定 `en,ko,zh`（英語・韓国語・簡体字中国語）。英語だけなら `en`、繁体字は `zh-tw`。翻訳元と同じ言語は自動で除く |
| `DRGT_OUTGOING_MIN_LENGTH` | この文字数未満の発言は翻訳しない。既定 `2` |
| `DRGT_OUTGOING_IGNORE_PREFIXES` | この文字で始まる発言は翻訳しない（コマンドなど）。カンマ区切り。既定 `/,!,.` |
| `DRGT_RELAY_ENABLED` | ホストのとき、同僚ドワーフの発言の訳を全員に流すか。既定 `true` |
| `DRGT_RELAY_TARGETS` | 中継先の言語。既定 `ja,en,ko,zh`（発言者の言語は自動で除外） |
| `DRGT_RELAY_MAX_LANGS` | 1つの発言につき中継する言語数の上限。既定は `DRGT_RELAY_TARGETS` の数。それより小さくすると、末尾の言語が中継されないことがあるので起動時に警告します |
| `DRGT_RELAY_MAX_LINE_CHARS` | 中継の1行の上限文字数。既定 `0`（全言語を1行にまとめる） |
| `DRGT_INCOMING_FORMAT` | 表示形式。`{sender}` `{text}` `{lang}` `{original}` が使えます |
| `DRGT_INCOMING_SKIP_LANGUAGES` | この言語は自分のチャットに訳を出さない。既定は `DRGT_INCOMING_TARGET` と同じ（ホストの中継はこの設定に関わらず動きます） |
| `DRGT_CACHE_ENABLED` | 翻訳結果を保存するか |
| `DRGT_OVERLAY_ENABLED` | ゲーム内表示が使えないときの保険となる小窓 |
| `DRGT_OVERLAY_HIDE_AFTER` | 小窓を引っ込めるまでの秒数。既定 `12`、`0` で出しっぱなし |

OS 側に同名の環境変数がある場合は、そちらが `settings.ini` より優先されます。

### 言語を変える

**ふつうは初めて起動したときの質問 `[1]` で選ぶだけで済みます。** 選んだ言語に合わせて
`DRGT_UI_LANG` / `DRGT_INCOMING_TARGET` / `DRGT_INCOMING_FORMAT` / `DRGT_OUTGOING_SOURCE` /
`DRGT_OUTGOING_TARGETS` / `DRGT_RELAY_TARGETS` が
まとめて書かれます（繁体字中国語のときは `DRGT_INCOMING_SKIP_LANGUAGES` も。
言語判定が簡体字と繁体字を見分けられないため）。あとから変えたいときや、一覧に無い言語を使いたいときは
`settings.ini` を直してください（`settings.ini` を削除して `DRGTranslate.exe` を起動し直すと、[1] から選び直せます）。

> 0.7.0 までの版は、初めて起動したときに `DRGT_INCOMING_SKIP_LANGUAGES` と `DRGT_RELAY_MAX_LANGS` も
> 書いていました。この2行が `#` 無しで残っていると、言語を直しても追従しません。
> 行頭に `#` を付けるか、`settings.ini` を削除して `DRGTranslate.exe` を起動し直してください。
> ただし `[1]` で繁体字中国語を選んだ場合の `DRGT_INCOMING_SKIP_LANGUAGES=zh` は
> いまも必要な行なので、そのままにしてください。

言語は `ja`（日本語）/ `en`（英語）/ `ko`（韓国語）/ `zh`（中国語・簡体字）/
`zh-tw`（中国語・繁体字）/ `ru`（ロシア語）のように書きます。

たとえば **英語で読み書きする人**が、日本語・韓国語で話す同僚ドワーフと働く場合は次のようにします。

```ini
# 受信: 他の人の発言を英語にする（英語の発言は訳さない）
DRGT_INCOMING_TARGET=en
DRGT_INCOMING_FORMAT=[TL] {sender}: {text}

# 送信: 英語で打った発言を日本語と韓国語にする
DRGT_OUTGOING_SOURCE=en
DRGT_OUTGOING_TARGETS=ja,ko

# 中継: 自分の言語（en）を必ず入れる
DRGT_RELAY_TARGETS=en,ja,ko
```

- **送信で訳されるのは `DRGT_OUTGOING_SOURCE` の言語で打った発言だけ**です。
  それ以外の言語で打った発言はそのまま送られます。
- `DRGT_INCOMING_SKIP_LANGUAGES` は書かなくてよいです。省略すると
  `DRGT_INCOMING_TARGET` と同じ言語になります（英語で読むなら英語の発言は訳さない）。
  自分が読める言語を足したいときだけ書いてください（日本語で読むが英語も読めるなら `ja,en`）。
- **`DRGT_RELAY_TARGETS` には自分の言語を入れてください。** ホスト（マルチ）では
  自分が読む訳もこの行から読むので、外すと自分の画面に何も出なくなります。
- 言語は文字の種類で見分けています。そのため `en` は英語だけでなく、ドイツ語や
  スペイン語などラテン文字の言語すべてを指します。`DRGT_INCOMING_SKIP_LANGUAGES=en`
  にすると、これらの言語の発言も訳さなくなります。
- 同梱の用語集（`glossary.json`）の訳は、いまは日本語だけです。受信の訳す先が日本語以外のときは、
  その言語の訳が用語集にあれば使われます（`Rock and Stone!` のような掛け声はどの言語でもそのまま出ます）。

### 翻訳サービスの設定

使う翻訳サービスは `DRGT_PROVIDER` で切り替えます。サービスごとの特徴と料金は
[始める前に](#始める前に翻訳サービスの-apiキーを用意する)を見てください。

**DeepL**

```ini
DRGT_PROVIDER=deepl
DEEPL_AUTH_KEY=xxxxxxxx-....-xxxxxxxxxxxx:fx
```

**Claude**

```ini
DRGT_PROVIDER=claude
ANTHROPIC_API_KEY=sk-ant-...
```

既定モデルは **`claude-haiku-4-5`** です。チャットは1行程度の短文なので、
これで十分なうえ最速・最安です。訳が物足りなければ `DRGT_CLAUDE_MODEL` を上げてください。

| model | 入力/出力 (100万トークンあたり) | 目安 |
|---|---|---|
| `claude-haiku-4-5` （既定） | $1 / $5 | 短いチャットならこれで十分 |
| `claude-haiku-5-5` | $0.10 / $0.50 | 新しい Haiku。料金をさらに抑えたいとき |
| `claude-sonnet-5` | $2 / $10 | 言い回しの自然さを上げたいとき |
| `claude-opus-5` | $5 / $25 | 長文や込み入った内容も混ざるとき |

1回の翻訳（API の呼び出し1回）はシステムプロンプト込みで入力約1,500トークン・出力30〜60トークンなので、
Haiku 4.5 なら**おおよそ1000回の翻訳で $1.7 程度**です（あくまで目安）。用語集やキャッシュで済んだ
発言は API を呼ばないので、そのぶん安くなります。
Sonnet 5 / Opus 5 では、続けて翻訳するとシステムプロンプトの部分がキャッシュから読まれ、
その部分は1割の料金になります（5分以上あいたあとの1回は、キャッシュへの書き込みで1.25倍。
Haiku 4.5 はプロンプトが短すぎてキャッシュされません）。

モデルに合わせて送る内容は自動で調整するので、`DRGT_CLAUDE_EFFORT` と
`DRGT_CLAUDE_REFUSAL_FALLBACK` の `auto` はそのままにしておいて問題ありません。

**OpenAI**

```ini
DRGT_PROVIDER=openai
OPENAI_API_KEY=sk-...
#DRGT_OPENAI_MODEL=gpt-4o-mini
```

既定モデルは最安・最速の `gpt-4o-mini` です。

**`DRGT_OPENAI_BASE_URL` を設定すれば OpenAI 互換の別エンドポイントに向けられます。**
Ollama / LM Studio / llama.cpp などのローカルLLMを指定すれば、チャット本文を
一切外部に出さずに翻訳できます。

```ini
DRGT_PROVIDER=openai
OPENAI_API_KEY=dummy
DRGT_OPENAI_BASE_URL=http://localhost:11434/v1
DRGT_OPENAI_MODEL=qwen2.5:7b
```

### LLM を使うときの注意

- **1回の送信で複数言語をまとめて訳します。** 英語＋韓国語＋中国語でも API 呼び出しは1回です。
- **API を呼ぶのは実際に発言したときだけです。** 入力中には翻訳を投げないので、
  打ちかけてやめた文章に課金されることはありません。
- **暴言などで翻訳を拒否されることがあります。** その1件だけ翻訳されず、
  ゲームの動作には影響しません。`claude-opus-5` など対応モデルを使う場合は
  自動で別モデルへ回す設定（`DRGT_CLAUDE_REFUSAL_FALLBACK`）が働きます。
- 応答は機械翻訳よりわずかに遅めです。原文の直後に翻訳が届くまで
  少し間が空きます。
- チャット本文が Anthropic / OpenAI に送信されます。外部に出したくない場合は
  上記のとおり `openai` + `DRGT_OPENAI_BASE_URL` でローカルLLMに向けてください。

### `glossary.json` — 用語集

`Rock and Stone!` のような定型句を、APIを経由せず即座に置き換えます。
DRG の頻出フレーズを最初から登録済みです（exe に同梱されています）。

自分で追記したいときは、[bridge/glossary.json](bridge/glossary.json) をダウンロードして
**exe と同じフォルダ**に置き、編集してください。同梱のものの代わりにそちらが使われます。

日本語の用語は [DRG 日本語 Wiki](https://wikiwiki.jp/rockandstone/) に合わせています
（ナイトラ / ビスモル / エノアパール など）。Wiki にまだ無い Season 07 の用語は、
ゲーム内の日本語に合わせています。`Bulk Detonator` は正式には
「グリフィッドバルクデトネーター」ですが、日本語圏では **デトネーター** で通じるため
そちらを採用しています。

```json
{
  "incoming": { "leaf lover": { "ja": "リーフラバー（軟弱者）", "ko": "리프 러버(겁쟁이)" } },
  "outgoing": { "ありがとう": { "en": "Thanks!", "ko": "고마워요!", "zh": "谢谢！" } }
}
```

`incoming` の値は言語ごとの訳です。`"*"` にすると、どの言語でもその文字列をそのまま使います。
訳を空にした語（`{"*": ""}`）は訳しません。API も呼ばず、画面にも出さず、中継もしません。
同梱の用語集では `gg`、`r?`（準備できた？）、`nt`（ナイストライ）のような、訳すまでもない略語をこうしています。

キーは空白・記号・大文字小文字を無視して照合されるので、`rock and stone` と
`Rock and Stone!!` は同じ扱いになります。

### `config.lua` — ゲーム内の挙動

ゲームフォルダの `FSD\Binaries\Win64\ue4ss\Mods\DRGTranslate\Scripts\config.lua` にあります
（v0.8.4 以前の DRGTranslate で UE4SS を入れた場合は `Win64\Mods\...`）。

| 項目 | 説明 |
|---|---|
| `host_relay.interval_ms` | 中継を送る間隔。発言が重なったときの詰まり防止。既定 `700` |
| `host_relay.sender` | 中継行の送信者名。`self`（自分）/ `original`（元の発言者） |
| `display.strategy` | 翻訳の表示方法。`auto` / `gamestate` / `widget` / `off` |
| `debug` | UE4SS コンソールに詳細ログを出す |

ファイル内の説明は、どの言語の人でも読めるように英語で書いてあります。
`config.lua` を書き換えたら **ゲームを再起動**してください。
`settings.ini` を削除して `DRGTranslate.exe` を起動し直したときや、[新しい版にしたとき](#新しい版にするとき)は
MOD が入れ直され、編集していた `config.lua` は `Mods\DRGTranslate.bak` に退避されます。

---

## 動作確認の状況

- 配布している exe をそのまま使い、実機（ソロのホスト）で、日本語の送信・受信の訳・
  中継・F9 の切り替え・日本語/韓国語/中国語の表示までは確認しています。
- 英語で打った発言を日本語・韓国語に訳す設定（[言語を変える](#言語を変える)）も実機で確認しています。
- UE4SS は v4.0.0（新しく入れた場合と、v3.0.1 から更新した場合）と v3.0.1 のどれでも、実機（ソロのホスト）で
  送信・受信の訳・F9 の切り替えを確認しています。
- DeepL / Claude / OpenAI の3つとも、実際に翻訳できることを確認しています。
- 初めて起動したときの質問と黒い窓のメッセージは、配布と同じ手順でビルドした exe を Windows で動かし、
  6言語すべてで確認しています。
- ゲームの言語設定に繁体字中国語とロシア語の項目があることは確認しました（ゲームのデータから）。
  ただし**その2つで訳文が実際に描画されるところは未確認です**（日本語・韓国語・簡体字中国語は確認済み）。
- 複数人の部屋は、1台の PC でゲームを2つ動かして直接つなぎ、ホストとクライアントのどちらでも送信・受信の
  訳が出ることと、中継が相手に届くことを確認しています。**Steam を通した、ふだんの部屋ではまだ確認していません。**
- 小窓（`DRGT_OVERLAY_ENABLED=true`）は、実機でゲームの上に表示され、入力欄から送れることまで確認しています。

---

## トラブルシューティング

> 下に出てくる `Win64\ue4ss` は、v0.8.4 以前の DRGTranslate で UE4SS を入れた場合は `Win64` と
> 読み替えてください（そのあと UE4SS を更新していても同じです）。

**ゲームが起動直後にクラッシュする（EXCEPTION_ACCESS_VIOLATION）**
: まず MOD を切り分けます。`FSD\Binaries\Win64\dwmapi.dll` の名前を
  `dwmapi.dll.off` に変えると UE4SS ごと無効になり、素のゲームに戻ります。
  これで直るならクラッシュは UE4SS 側です。次を確認してください。

  1. `Win64\ue4ss\UE4SS-settings.ini` の `bUseUObjectArrayCache` が `false` になっているか。
     `true` だと UE4SS が古いオブジェクトのポインタを読んで落ちることがあります。
  2. `Win64\ue4ss\Mods\mods.txt` で UE4SS 同梱のサンプル MOD（`ConsoleEnablerMod`、
     `BPModLoaderMod` など）が `: 0` になっているか。翻訳には不要で、
     エンジン内部を書き換えるためクラッシュ源になりやすいものです。

  どちらも v0.2.1 以降は、初めて起動したときに自動でやります。古い版で入れた場合は、
  `settings.ini` を削除してから `DRGTranslate.exe` を起動し、最初と同じ質問に
  答え直すと直ります。
  それでも落ちる場合は `mods.txt` の `DRGTranslate : 1` を `: 0` にして起動し、
  MOD 本体が原因かどうかを切り分けてください。
  UE4SS が更新されてから落ちるようになった場合は、ほかの MOD が v4.0.0 に対応しているか
  確かめてください（[新しい版にするとき](#新しい版にするとき)）。

  なお v0.2.2 には、起動直後に落ちる不具合がありました。v0.2.3 で解消しています。

**MODが読み込まれない**
: `FSD\Binaries\Win64` に `dwmapi.dll` が、`FSD\Binaries\Win64\ue4ss` に `UE4SS.dll` があるか
  確認してください。`Win64\ue4ss\Mods\mods.txt` に `DRGTranslate : 1` の行が必要です。
  読み込み状況は `Win64\ue4ss\UE4SS.log` に出ます（起動のたびに書き直されます）。
  なお UE4SS の別窓コンソールは安定性のため既定で切ってあります。見たいときは
  `Win64\ue4ss\UE4SS-settings.ini` の `GuiConsoleEnabled` を `1` にしてください。

**`Failed to load UE4SS.dll` と出て、ゲームが起動しない**
: `UE4SS.dll` があるのに出るときは、PC の Visual C++ ランタイムが古くて読み込めていません（次の項目）。

  `UE4SS.dll` が無くなっているのは、ウイルス対策ソフトに隔離されたときなどです。
  隔離されていれば、元に戻して除外に加えてください。そうでなければ、`settings.ini` を削除してから
  `DRGTranslate.exe` を起動し、最初と同じ質問に答え直すと入れ直します。

  先にゲームだけ動かしたいときは、`FSD\Binaries\Win64\dwmapi.dll` の名前を `dwmapi.dll.off` に変えてください。

**「Visual C++ ランタイムが古く、UE4SS v4.0.0 を読み込めません」と出る**
: Microsoft の[最新の Visual C++ ランタイム（x64）](https://aka.ms/vc14/vc_redist.x64.exe)を入れてから、
  `DRGTranslate.exe` を起動し直してください。UE4SS v4.0.0 には 14.29 以上が必要ですが、Steam がゲームと
  一緒に入れるのは 14.28 です。

**UE4SS のログに `Lost the bridge` と出る**
: `DRGTranslate.exe` が動いていません。ゲームより先に起動してください。

**翻訳が表示されない**
: `FSD\Binaries\Win64\ue4ss\UE4SS.log` に `hook registered: ...` が3行出ているか確認してください。
  出ていない場合、ゲームのアップデートで関数名が変わった可能性があります。
  もっと詳しく見たいときは `config.lua` の `debug = true` にしてください。
  表示だけができない場合は `settings.ini` の `DRGT_OVERLAY_ENABLED=true` にすると
  小窓に出せます（ゲームの表示設定を「ウィンドウ(フルスクリーン)」にしてください）。

**日本語が □□□ になる**
: ゲームの言語設定を日本語にしてください。

**自分の発言だけ翻訳を止めたい**
: `settings.ini` で `DRGT_OUTGOING_ENABLED=false` にしてください。受信の翻訳だけが残ります。

**ホスト（マルチ）のとき、受信の訳がいつもの書式で出ない／何も出ない**
: 仕様です。ホストのチャット欄に出したものは全員に届くので、受信の訳は中継の行として
  1行にまとめて流しています（[自分がホストのときの中継](#自分がホストのときの中継)）。
  既定では中継の言語に日本語が含まれるので、その行で読めます。
  中継を切っている場合、または `DRGT_RELAY_TARGETS` から日本語を外した場合は何も出ないので、
  `settings.ini` の `DRGT_OVERLAY_ENABLED=true` にすると小窓に出せます。
  小窓は翻訳が届いたときだけ出て、12秒で引っ込みます（`DRGT_OVERLAY_HIDE_AFTER`）。
  ゲームの表示設定は「ウィンドウ(フルスクリーン)」にしないと前面に出ません。
  小窓の ✕ や Esc は窓を隠すだけで、翻訳は止まりません（次の訳が届けばまた出ます）。
  小窓の入力欄に打った文は、チャット欄から打ったときと同じく原文と訳の2通で送られます。

---

## 注意

- UE4SS は Deep Rock Galactic 公式の MOD 管理（mod.io）の外側で動く仕組みです。導入は自己責任でお願いします。
- 翻訳して送った発言は当然ながら同僚ドワーフにも見えます。誤訳もそのまま送られます。
- **翻訳のため、他プレイヤーの発言を含むチャット本文が外部サービス（DeepL / Anthropic /
  OpenAI）へ送信されます。** 発言者本人の同意は得られません。外部に出したくない場合は
  `openai` + `DRGT_OPENAI_BASE_URL` でローカルLLMに向けてください。
- チャット本文は `cache.json`（exe と同じフォルダ）にも保存されます。不要なら `settings.ini` の
  `DRGT_CACHE_ENABLED=false` にしてください。
- `claude` / `openai` は従量課金です。実際に発言したときだけ API を呼びます。

---

## 開発者向け

| | |
|---|---|
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | 仕組み、ソースから使う方法、exe のビルド、リリース、ファイル構成 |
| [docs/INTERNALS.md](docs/INTERNALS.md) | 解析した DRG 側 API のメモ |

---

## ライセンス

このリポジトリのコードとドキュメントは **MIT License** です（[LICENSE](LICENSE)）。

### 非公式MODであることについて

本プロジェクトは **Ghost Ship Games とは無関係の非公式なファンプロジェクト**です。
公認・後援・提携のいずれもありません。
"Deep Rock Galactic" およびゲーム内の名称・用語は Ghost Ship Games の商標または
著作物であり、本リポジトリでは相互運用の説明に必要な範囲で言及しているだけです。
ゲームのアセット・コード・実行ファイルは一切含んでいません。

導入前に Ghost Ship Games の UGC ポリシーをご確認ください。

### 依存・参照している第三者のもの

| | ライセンス | 扱い |
|---|---|---|
| [UE4SS](https://github.com/UE4SS-RE/RE-UE4SS) | MIT | **同梱していません**。入っていないときと古いときに、公式リリースから取得します |
| [DRG-Modding/FSD-Template](https://github.com/DRG-Modding/FSD-Template)<br>[DRG-Modding/Header-Dumps](https://github.com/DRG-Modding/Header-Dumps) | 未設定 | コードは取り込んでいません。下記参照 |
| DeepL / Anthropic / OpenAI | 各社の利用規約 | APIキーは利用者が用意します。各社の規約は利用者の責任で遵守してください |

`docs/INTERNALS.md` に載せている関数シグネチャ・構造体定義は、**ゲーム本体の
実行ファイルから直接抽出して確認したもの**です（抽出手順も同ドキュメントに記載）。
上記コミュニティリポジトリは裏取りの相互参照として挙げているだけで、
それらのファイルを取り込んではいません。

### 免責

MIT License のとおり無保証です。UE4SS は Deep Rock Galactic 公式のMOD管理
（mod.io）の外側で動作します。導入・利用によって生じたいかなる不具合・
アカウント上の不利益についても、作者は責任を負いません。
