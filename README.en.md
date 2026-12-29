# DRG Chat Translator (DCT)

[日本語](README.md) | **English** | [한국어](README.ko.md) | [简体中文](README.zh.md) | [繁體中文](README.zh-TW.md) | [Русский](README.ru.md)

A mod that translates Deep Rock Galactic chat for you.

*An unofficial fan project. Not affiliated with Ghost Ship Games.*

| What it does | Host (multiplayer) | Host (solo) | Client |
|---|:---:|:---:|:---:|
| **Incoming** — translate what your fellow dwarves say into your language and show it in chat | Yes | Yes | Yes |
| **Outgoing** — translate what you say into other languages before it is sent | Yes | Yes | Yes |
| **Relay** — push translations of other people's messages to everyone's chat | Yes | No | No |

"Host" means you started the game; "client" means you joined someone else's.

The first time you start it, it asks which language you read and writes the settings to match. If you pick
English, chat in Japanese, Korean, Chinese and so on is turned into **English**, and
what you type in English is translated into **Japanese, Korean and Chinese (simplified)**.
Every language pair can be changed in the settings file (`settings.ini`), so translating
Japanese into Korean only, or English into German, works too
([Change the language](#change-the-language)).

```
Karl: 気をつけろ、大群が来るぞ
[TL] Karl: Watch out, swarm incoming

(when you type "please heal me")
You: please heal me
You: 回復お願いします / 회복 부탁드립니다 / 请帮我治疗一下
```

It is two pieces: a mod that goes into the game (it runs on top of UE4SS, an external
tool for mods) and a small program that calls the translation service
(`DRGTranslate.exe`) and stays running in the background.

> An unofficial fan project, not affiliated with Ghost Ship Games. MIT License.
> See [License](#license) for details.

Running from source, building the exe and how the internals work are covered in the
[developer guide](docs/DEVELOPMENT.md) (Japanese).

---

## Before you start: get an API key

Translation is done by an outside service. **Before you use this, sign up with one of
these and create an "API key".** An API key is a string of text that lets this program
use that service on your behalf; you paste it when `DRGTranslate.exe` asks for it the
first time you start it. Without one, you cannot get past that question.

| Service | Strengths | Price | Sign up / create a key |
|---|---|---|---|
| **DeepL** (default) | The most natural of the machine translators | Has a free tier. Paid plan once you use it up | https://www.deepl.com/pro-api |
| **Claude** (Anthropic) | Handles slang, abbreviations and typos. Reads `bulk inc`, `res me` in context | Pay for what you use. With the default Claude Haiku 4.5, **about $1.8 per 1000 translations** | https://platform.claude.com/settings/keys |
| **OpenAI** | Handles slang, abbreviations and typos. Reads `bulk inc`, `res me` in context | Pay for what you use. With the default gpt-4o-mini, **about $0.1–0.2 per 1000 translations** | https://platform.openai.com/api-keys |

If your chat is mostly ordinary conversation, DeepL is enough. Pick Claude or OpenAI if
you want better accuracy in public lobbies full of abbreviations and typos. Set phrases
like `Rock and Stone` are handled by the glossary, so they come out the same whichever
service you use.

- Prices and free-tier terms change. Check the service's own pricing page before you
  sign up.
- **Never share your API key.** Anyone who has it can spend your money.

---

## Install

Download `DRGTranslate-vX.Y.Z-win64.zip` from
[**Releases**](https://github.com/astail/drg-chat-translator/releases) and unzip it.
It contains:

```
DRGTranslate.exe      everything you need
settings.example.ini  a sample settings file (every option, explained)
README.txt            a short guide
LICENSE               the MIT license
```

**Just double-click `DRGTranslate.exe`.** There is normally nothing else to install (if the
Visual C++ runtime on your PC is too old, you are asked to update it). The only thing you
need to bring is an API key for a translation service
([Before you start](#before-you-start-get-an-api-key)).

The first time it runs, it walks you through the following. **It asks for your language
first, and everything after that is shown in the language you picked.**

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
    番号 / number [1]: 2
    OK  Using English (incoming -> en / outgoing -> ja,ko,zh)
[2] Looking for Deep Rock Galactic
    OK  G:\SteamLibrary\steamapps\common\Deep Rock Galactic
[3] Checking UE4SS
    !!  UE4SS is not installed. The mod needs it to run.
    Downloading...
    OK  Installed: ...\FSD\Binaries\Win64
[4] Copying the mod
    OK  ...\Mods\DRGTranslate
    OK  Registered in mods.txt (DRGTranslate : 1)
[5] Choose a translation service
      1) DeepL    Machine translation. Has a free tier
      2) OpenAI   Good with slang and typos. Pay as you go
      3) Claude   Good with slang and typos. Pay as you go. Cheapest Haiku by default
    number [1]:
    Paste your API key (blank to cancel):
[6] Testing one translation
      気をつけろ、大群が来るぞ
        → Watch out, swarm incoming
    OK  Translation works
```

The language you pick is stored as `DRGT_UI_LANG` in `settings.ini` and used on every
later launch too (the messages in the console window are in that language as well).

Once you have answered them the translator keeps running, so leave the window open and
start the game.

Your answers are saved in `settings.ini` next to the exe. From the second launch on
`settings.ini` is there, so these questions are skipped and it goes straight to running.

**To choose the language, game folder or API key again, or to reinstall the mod**, delete
`settings.ini` (next to the exe) and start `DRGTranslate.exe`. Questions `[1]` to `[6]`
above come up again (you will have to paste your API key again, so keep it at hand).

### Updating to a new version

1. Close the game.
2. Download the new version's zip and extract it.
3. Copy `settings.ini` from the old version's folder into the new version's folder.
4. Start the new version's `DRGTranslate.exe`.

When it starts, it replaces the mod in the game folder with the new version if the mod
there is older (the console window says something like "Updated the MOD in the game
folder from 0.8.1 to 0.8.2"). The previous mod is kept in `Mods\DRGTranslate.bak`. If the
game was running at that time, close the game and start it again to load the new mod.

If the game folder cannot be found (for example because you typed the game's location
in yourself), the mod is not replaced automatically. In that case, as the console window
says, close the game, delete `settings.ini` and start `DRGTranslate.exe` again.

**UE4SS (the external tool the mod runs on) is updated automatically too, if it is older than
v4.0.0.** That means v3.0.1, which DRGTranslate v0.8.4 and earlier installed. When you start
`DRGTranslate.exe`, it downloads the official release, replaces the old version and says
"Updated UE4SS to v4.0.0" in the console window. If the game is running, the new version is
used from the next launch. Only `UE4SS.dll` is replaced (the old one is kept as
`UE4SS.dll.bak`); your other mods and settings stay as they are. If the Visual C++ runtime on
your PC is too old, UE4SS cannot be updated: follow the message in the console window to
install a newer one (the old UE4SS keeps working until then).

If one of your other mods does not support v4.0.0, though, the game may crash or that mod may
stop working (mods written in C++ have to be rebuilt for each UE4SS version). Install a newer
version of that mod. If you really need v3.0.1 back, close the game, delete `UE4SS.dll` and
rename `UE4SS.dll.bak` to `UE4SS.dll`. Use DRGTranslate v0.8.4 as well (newer versions update
UE4SS every time they start).

> **About antivirus warnings**
>
> This exe is not code-signed, so Windows Defender and some security software may warn
> about it. It is the usual false positive for an unsigned exe built with PyInstaller;
> the contents are exactly the source in this repository. If it bothers you, you can run
> from source instead (see the [developer guide](docs/DEVELOPMENT.md), Japanese).

`settings.ini` (settings and API key) and `cache.json` are created **next to the exe**,
so put the exe somewhere writable (not inside `Program Files`, for example).

### Removing it

1. Close the game and `DRGTranslate.exe`.
2. Delete `dwmapi.dll` from `FSD\Binaries\Win64` in the game folder. UE4SS no longer loads, and you are back
   to the plain game. If you also use UE4SS for other mods, keep that file and delete only `DRGTranslate` and
   `DRGTranslate.bak` inside the `Mods` folder (`Win64\ue4ss\Mods` or `Win64\Mods`).
3. Delete the folder that contains `DRGTranslate.exe`, and `%APPDATA%\DRGTranslate` (`settings.ini` contains
   your API key).

The UE4SS files that are left do nothing on their own, and you can delete them as well: the `ue4ss` folder in
`Win64` or, if you updated from v3.0.1, `UE4SS.dll`, `UE4SS.dll.bak`, `UE4SS-settings.ini`, `UE4SS.log` and
`Mods` directly in `Win64`.

---

## How to use it

1. **Start `DRGTranslate.exe`** (a console window opens — do not close it)
2. **Start Deep Rock Galactic**
3. Chat as you normally would

If something is missing from the settings, a warning appears in the console window right
after it starts.

```
provider=openai / incoming -> en / outgoing -> ja,ko,zh
==============================================================
Not ready to translate:
  Set OPENAI_API_KEY in settings.ini (https://platform.openai.com/api-keys)
==============================================================
```

**If you do not see that warning, you are good to start the game.**

| Situation | What happens |
|---|---|
| A fellow dwarf writes in Japanese/Korean/Chinese | The English translation appears on the next line |
| You write in English | It is translated into Japanese, Korean and Chinese and sent |
| You write in another language | Sent as is (not translated) |
| A message starting with `/` `!` `.` | Not translated (meant for commands) |
| **While you host** | Translations of other people's messages also go to everyone's chat ([below](#relaying-while-you-host)) |
| **F9** | Turns translation on and off (turning it off also drops anything queued for relay)<br>The change is shown on screen as `[DRGTranslate] Translation OFF` (everything the mod prints in game is plain ASCII so that it is readable whatever language the game runs in). While you host with other dwarves present it cannot be shown in game, so it goes to the console window instead |

The languages above assume the settings written for English.
[Change the language](#change-the-language) and "English" becomes whatever you picked.

> **Set the game language to the one you read.**
> If the game's font does not contain your characters, translations show up as boxes
> (□□□). This matters for Japanese, Korean, Chinese and Russian.

### How your own messages are sent

Translation goes over the network, so the result is not ready the instant you press
Enter. So **what you typed is sent as is, and the translation follows as a second
message** once it arrives.

```
You: please heal me
You: 回復お願いします / 회복 부탁드립니다 / 请帮我治疗一下
```

The original stays in the chat, so any dwarf who reads English can read it directly, and
when a translation goes wrong everyone can still see what it started from.

### Relaying while you host

You are the only one running the mod, so normally you are the only one who sees the
translations. **Only while you host a multiplayer game** can translations of other
people's messages be pushed to everyone's chat. That lets two dwarves who both lack the
mod understand each other.

The speaker's own language is left out, and **every language goes on one line**
(the same shape as your own translated messages). Languages are not labelled.

```
Karl: 気をつけろ、大群が来るぞ          <- a Japanese message
You: Karl: Watch out, swarm incoming / 조심해, 무리가 온다 / 小心，虫群来了
```

The `Karl:` at the front says whose message was translated (the relay is sent under the
host's name, so without it nobody could tell).

| Speaker's language | What gets relayed |
|---|---|
| Japanese | English, Korean, Chinese |
| Korean | English, Japanese, Chinese |
| Chinese | English, Japanese, Korean |
| English | Japanese, Korean, Chinese |
| Anything else (Russian and so on) | English, Japanese, Korean, Chinese |

English messages are relayed too. They are not shown translated on your own screen
(messages in your own language are not translated by default — showing something you can
already read twice just gets in the way), but they do reach dwarves who read other
languages. So even when a dwarf who writes in English does not have the mod, what they
say reaches the ones who do not read English.

- **Nothing is relayed when you host solo or play as a client.** Solo there is nobody to
  read it, so only your own translation is made and shown on your screen. As a client,
  the mod will not fill up somebody else's lobby chat.
- The translation shares the **one API call** already made for the incoming message
  (it just covers more languages).
- Messages that come out the same as the original, such as `Rock and Stone!`, are not
  relayed.
- To turn it off, put `DRGT_RELAY_ENABLED=false` in `settings.ini`. The languages and the
  format can be changed there too, with the `DRGT_RELAY_*` options.
- If lines get cut off by the game for being too long, set something like
  `DRGT_RELAY_MAX_LINE_CHARS=200` and lines are split at that length (the default `0`
  never splits).

> This definitely adds chat traffic. It is pleasant in a small lobby with friends, but in
> a busy public game narrowing it down, for example `DRGT_RELAY_TARGETS=en,ja`, is a good
> idea. **Keep your own language in the list.** While you host a multiplayer game the
> translation you read comes from this very line, so removing it leaves your own screen
> empty.

---

## Settings

### `settings.ini` — everything about translation

Double-click **`settings.ini`** next to the exe and it opens in Notepad (it is created
the first time you start `DRGTranslate.exe`). Save your changes and restart `DRGTranslate.exe`.
On a PC that hides file extensions it shows up as `settings`.

**Every option is listed with its default value and commented out.**
Just remove the leading `#` from the line you want to change.

```ini
# Which translation service to use: deepl / claude / openai
DRGT_PROVIDER=openai

# OpenAI  https://platform.openai.com/api-keys
OPENAI_API_KEY=sk-...

# Target languages (comma separated). Use just en if English is enough
#DRGT_OUTGOING_TARGETS=en,ko,zh
```

The main options are below. Every option is explained inside `settings.ini` itself.

| Key | What it does |
|---|---|
| `DRGT_UI_LANG` | Language of the first-launch questions and the console window. `ja` / `en` / `ko` / `zh` / `zh-tw` / `ru`. When unset, the same language as `DRGT_INCOMING_TARGET` |
| `DRGT_PROVIDER` | `deepl` / `claude` / `openai` |
| `DEEPL_AUTH_KEY`<br>`ANTHROPIC_API_KEY`<br>`OPENAI_API_KEY` | API keys. You only need the one for the service you use |
| `DRGT_INCOMING_TARGET` | Which language incoming messages are translated into |
| `DRGT_OUTGOING_SOURCE` | Which language you type in (messages in any other language are sent as is) |
| `DRGT_OUTGOING_TARGETS` | Languages your messages are translated into, for example `ja,ko,zh`. Use `en` for English only, `zh-tw` for traditional Chinese. The source language is dropped automatically |
| `DRGT_OUTGOING_MIN_LENGTH` | Messages shorter than this many characters are not translated. Default `2` |
| `DRGT_OUTGOING_IGNORE_PREFIXES` | Messages starting with one of these are not translated (commands and such). Comma separated. Default `/,!,.` |
| `DRGT_RELAY_ENABLED` | Whether to push translations of other people's messages to everyone while you host. Default `true` |
| `DRGT_RELAY_TARGETS` | Languages to relay into (the speaker's own language is dropped automatically) |
| `DRGT_RELAY_MAX_LANGS` | How many languages one message may be relayed into. Defaults to the number of `DRGT_RELAY_TARGETS`; if you set it lower, DRGTranslate warns at startup because the last languages can be dropped |
| `DRGT_RELAY_MAX_LINE_CHARS` | Character limit for one relayed line. Default `0` (everything on one line) |
| `DRGT_INCOMING_FORMAT` | How a translation is shown. `{sender}` `{text}` `{lang}` `{original}` work |
| `DRGT_INCOMING_SKIP_LANGUAGES` | Languages that get no translation in your own chat. Defaults to the same as `DRGT_INCOMING_TARGET` (host relay works regardless of this) |
| `DRGT_CACHE_ENABLED` | Whether to store translations |
| `DRGT_OVERLAY_ENABLED` | A small window, as a backup when in-game display does not work |
| `DRGT_OVERLAY_HIDE_AFTER` | Seconds before the small window hides. Default `12`, `0` keeps it visible |

An environment variable of the same name set in Windows takes priority over
`settings.ini`.

### Change the language

**Normally picking a language at question `[1]` on the first launch is all you need.**
It writes `DRGT_UI_LANG`, `DRGT_INCOMING_TARGET`, `DRGT_INCOMING_FORMAT`,
`DRGT_OUTGOING_SOURCE`, `DRGT_OUTGOING_TARGETS` and `DRGT_RELAY_TARGETS`
together to match (plus `DRGT_INCOMING_SKIP_LANGUAGES` for
traditional Chinese, because the language check cannot tell it apart from
simplified). Edit `settings.ini` when you want to change it later, or to use a
language that is not on the list (deleting `settings.ini` and starting
`DRGTranslate.exe` again lets you pick another one at `[1]`).

> Versions up to 0.7.0 also wrote `DRGT_INCOMING_SKIP_LANGUAGES` and `DRGT_RELAY_MAX_LANGS`
> on the first launch. If those two lines are still there without a leading `#`, they stop
> following your language when you edit it. Put `#` in front of them, or delete
> `settings.ini` and start `DRGTranslate.exe` again.
> The one exception is `DRGT_INCOMING_SKIP_LANGUAGES=zh` written when you pick traditional
> Chinese at `[1]`: that line is still needed, so leave it as it is.

Languages are written like `ja` (Japanese), `en` (English), `ko` (Korean),
`zh` (Chinese, simplified), `zh-tw` (Chinese, traditional), `ru` (Russian).

For example, someone who **reads and writes Japanese** and works with dwarves who speak
English and Korean would use:

```ini
# Incoming: turn what others say into Japanese (Japanese messages are left alone)
DRGT_INCOMING_TARGET=ja
DRGT_INCOMING_FORMAT=[訳] {sender}: {text}

# Outgoing: translate what you type in Japanese into English and Korean
DRGT_OUTGOING_SOURCE=ja
DRGT_OUTGOING_TARGETS=en,ko

# Relay: always include your own language (ja)
DRGT_RELAY_TARGETS=ja,en,ko
```

- **Only messages written in `DRGT_OUTGOING_SOURCE` are translated on the way out.**
  Anything in another language is sent unchanged.
- You do not need to set `DRGT_INCOMING_SKIP_LANGUAGES`. When left out it is the same as
  `DRGT_INCOMING_TARGET` (if you read English, English messages are not translated). Set
  it only to add languages you can read yourself (`ja,en` if you read Japanese but
  English is fine too).
- **Keep your own language in `DRGT_RELAY_TARGETS`.** While you host a multiplayer game
  the translation you read comes from that line, so removing it leaves your screen empty.
- Languages are told apart by their script. That means `en` covers not only English but
  every language written in the Latin alphabet, German and Spanish included. With
  `DRGT_INCOMING_SKIP_LANGUAGES=en`, none of those are translated.
- The bundled glossary (`glossary.json`) only has Japanese translations for now. When incoming
  messages are translated into another language, an entry is used if the glossary has that
  language (chants such as `Rock and Stone!` are kept as they are in every language).

### Translation service settings

`DRGT_PROVIDER` picks the service. Strengths and prices are listed under
[Before you start](#before-you-start-get-an-api-key).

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

The default model is **`claude-haiku-4-5`**. Chat is about one line at a time, so this is
plenty, and it is the fastest and cheapest. Raise `DRGT_CLAUDE_MODEL` if the wording is
not good enough.

| model | input/output (per million tokens) | when to use it |
|---|---|---|
| `claude-haiku-4-5` (default) | $1 / $5 | Plenty for short chat |
| `claude-haiku-5-5` | $0.10 / $0.50 | The newer Haiku, when you want to pay even less |
| `claude-sonnet-5` | $2 / $10 | For more natural phrasing |
| `claude-opus-5` | $5 / $25 | When long or complicated messages show up too |

One translation (one API call) is roughly 1,600 input tokens (system prompt included) and
30–60 output tokens, so with Haiku 4.5 **1000 translations cost around $1.8** (a rough
figure). Lines handled by the glossary or the cache do not call the API, so they cost nothing.
With Sonnet 5 / Opus 5, back-to-back translations read the system prompt from the prompt
cache, and that part costs a tenth (the first one after a gap of 5 minutes or more costs
1.25x, because it writes the cache; Haiku 4.5's prompt is too short to be cached).

What gets sent is adjusted to the model automatically, so leaving `DRGT_CLAUDE_EFFORT`
and `DRGT_CLAUDE_REFUSAL_FALLBACK` on `auto` is fine.

**OpenAI**

```ini
DRGT_PROVIDER=openai
OPENAI_API_KEY=sk-...
#DRGT_OPENAI_MODEL=gpt-4o-mini
```

The default model is `gpt-4o-mini`, the cheapest and fastest.

**Set `DRGT_OPENAI_BASE_URL` to point at another OpenAI-compatible endpoint.**
Point it at a local LLM (Ollama, LM Studio, llama.cpp and so on) and chat text never
leaves your PC.

```ini
DRGT_PROVIDER=openai
OPENAI_API_KEY=dummy
DRGT_OPENAI_BASE_URL=http://localhost:11434/v1
DRGT_OPENAI_MODEL=qwen2.5:7b
```

### Things to know about the LLM providers

- **Several languages are translated in one request.** English plus Korean plus Chinese
  is still a single API call.
- **The API is called only when you actually say something.** Nothing is translated while
  you type, so a message you started and gave up on costs nothing.
- **A translation can be refused**, over abusive wording for example. Only that one
  message goes untranslated; the game is unaffected. On models that support it, such as
  `claude-opus-5`, the automatic fallback to another model
  (`DRGT_CLAUDE_REFUSAL_FALLBACK`) kicks in.
- Replies are a little slower than machine translation. There is a short gap between the
  original message and its translation.
- Chat text is sent to Anthropic / OpenAI. If you would rather it did not leave your PC,
  use `openai` with `DRGT_OPENAI_BASE_URL` pointed at a local LLM as described above.

### `glossary.json` — the glossary

Set phrases such as `Rock and Stone!` are replaced immediately, without going through the
API. Common DRG phrases are registered out of the box (the file is bundled in the exe).

To add your own, download [bridge/glossary.json](bridge/glossary.json), put it **next to
the exe** and edit it. It is used instead of the bundled one.

The Japanese terms follow the [DRG Japanese wiki](https://wikiwiki.jp/rockandstone/)
(ナイトラ / ビスモル / エノアパール and so on). Season 07 terms, which the wiki does not have
yet, follow the game's own Japanese text. `Bulk Detonator` is officially
「グリフィッドバルクデトネーター」, but **デトネーター** is what Japanese players actually
say, so that is what is used.

```json
{
  "incoming": { "leaf lover": { "ja": "リーフラバー（軟弱者）", "ko": "리프 러버(겁쟁이)" } },
  "outgoing": { "ありがとう": { "en": "Thanks!", "ko": "고마워요!", "zh": "谢谢！" } }
}
```

Each `incoming` entry maps language codes to translations. Use `"*"` for text that is used as is in every language.
An empty translation (`{"*": ""}`) means the word is left alone: no API call, nothing shown, nothing relayed.
The bundled glossary does this for abbreviations not worth translating, such as `gg`, `r?` (ready?) and `nt` (nice try).

Keys are matched ignoring spaces, punctuation and letter case, so `rock and stone` and
`Rock and Stone!!` are treated as the same phrase.

### `config.lua` — behaviour inside the game

It lives in the game folder, at
`FSD\Binaries\Win64\ue4ss\Mods\DRGTranslate\Scripts\config.lua`
(`Win64\Mods\...` if DRGTranslate v0.8.4 or earlier installed UE4SS).

| Option | What it does |
|---|---|
| `host_relay.interval_ms` | Delay between relayed lines, so they do not pile up. Default `700` |
| `host_relay.sender` | Name a relayed line is sent under. `self` (you) / `original` (the speaker) |
| `display.strategy` | How translations are displayed. `auto` / `gamestate` / `widget` / `off` |
| `debug` | Write verbose logs to the UE4SS console |

The file is commented in English so that it is readable whatever language you play in.
**Restart the game** after editing `config.lua`.
Deleting `settings.ini` and starting `DRGTranslate.exe` again, or
[updating to a new version](#updating-to-a-new-version), reinstalls the mod, and the
`config.lua` you edited is moved aside to `Mods\DRGTranslate.bak`.

---

## What has been tested

- Using the released exe as is, on a real machine (hosting solo): sending, translating
  incoming messages, relaying, the F9 toggle and Japanese/Korean/Chinese display all
  confirmed.
- Translating English messages into Japanese and Korean
  ([Change the language](#change-the-language)) confirmed on a real machine as well.
- With UE4SS v4.0.0 (both newly installed and updated from v3.0.1) and with v3.0.1, sending,
  translating incoming messages and the F9 toggle confirmed on a real machine (hosting solo).
- DeepL, Claude and OpenAI have all been confirmed to actually translate.
- The first-launch questions and the console messages were checked in all six languages, on Windows, using an
  exe built the same way the released one is.
- The game does list Traditional Chinese and Russian among its languages (confirmed from
  the game's own data). **Whether translations actually render in those two has not been
  checked** (Japanese, Korean and simplified Chinese have been).
- Playing with others has been checked by running two copies of the game on one PC and connecting them
  directly: sending and incoming translation work both as host and as client, and relayed lines reach
  the other player. **An ordinary lobby through Steam has not been checked yet.**
- The small window (`DRGT_OVERLAY_ENABLED=true`) has been checked in the real game: it shows over the
  game, and its input box sends chat.

---

## Troubleshooting

> If DRGTranslate v0.8.4 or earlier installed UE4SS, read `Win64\ue4ss` below as `Win64`
> (also if you have updated UE4SS since).

**The game crashes right after it starts (EXCEPTION_ACCESS_VIOLATION)**
: First find out whether mods are the cause. Rename `FSD\Binaries\Win64\dwmapi.dll` to
  `dwmapi.dll.off` and UE4SS is disabled entirely, leaving the plain game. If that fixes
  it, the crash is on the UE4SS side. Check the following.

  1. Whether `bUseUObjectArrayCache` in `Win64\ue4ss\UE4SS-settings.ini` is `false`. With
     `true`, UE4SS can read a stale object pointer and crash.
  2. Whether the sample mods that ship with UE4SS (`ConsoleEnablerMod`, `BPModLoaderMod`
     and so on) are set to `: 0` in `Win64\ue4ss\Mods\mods.txt`. They are not needed for
     translation, and since they alter engine internals they are a common source of crashes.

  Since v0.2.1 both are done automatically on the first launch. If you installed with an
  older version, delete `settings.ini`, start `DRGTranslate.exe` and answer the same
  questions as the first time again.
  If it still crashes, change `DRGTranslate : 1` in `mods.txt` to `: 0` and start the
  game to find out whether this mod itself is the cause.
  If the crashes started after UE4SS was updated, check whether your other mods support
  v4.0.0 (see [Updating to a new version](#updating-to-a-new-version)).

  Note that v0.2.2 had a bug that crashed the game right after startup. It was fixed in
  v0.2.3.

**The mod is not loaded**
: Check that `dwmapi.dll` is in `FSD\Binaries\Win64` and `UE4SS.dll` is in
  `FSD\Binaries\Win64\ue4ss`. `Win64\ue4ss\Mods\mods.txt` needs a `DRGTranslate : 1` line.
  What was loaded is written to `Win64\ue4ss\UE4SS.log` (rewritten on every launch).
  The separate UE4SS console window is off by default for stability; set `GuiConsoleEnabled`
  to `1` in `Win64\ue4ss\UE4SS-settings.ini` if you want to see it.

**The game does not start and says `Failed to load UE4SS.dll`**
: If `UE4SS.dll` is there, the Visual C++ runtime on your PC is too old to load it (see the next
  item).

  If `UE4SS.dll` is gone, your antivirus may have quarantined it. In that case, restore it and
  add an exclusion. Otherwise delete `settings.ini`, start `DRGTranslate.exe` and answer the same
  questions as the first time again; it will be installed again.

  To play without the mod in the meantime, rename `FSD\Binaries\Win64\dwmapi.dll` to
  `dwmapi.dll.off`.

**It says "The Visual C++ runtime on this PC is too old to load UE4SS v4.0.0"**
: Install the [latest Visual C++ runtime (x64)](https://aka.ms/vc14/vc_redist.x64.exe) from
  Microsoft, then start `DRGTranslate.exe` again. UE4SS v4.0.0 needs 14.29 or later, but the one
  Steam installs with the game is 14.28.

**The UE4SS log says `Lost the bridge`**
: `DRGTranslate.exe` is not running. Start it before the game.

**Translations do not show up**
: Check that `FSD\Binaries\Win64\ue4ss\UE4SS.log` has three `hook registered: ...` lines. If they are
  missing, a game update may have renamed the functions. For more detail, set
  `debug = true` in `config.lua`.
  If only the display is broken, set `DRGT_OVERLAY_ENABLED=true` in `settings.ini` to get
  a small window instead (set the game's display mode to "Windowed (Fullscreen)").

**Text shows up as □□□**
: Set the game language to the language you read.

**I want to stop translating only my own messages**
: Set `DRGT_OUTGOING_ENABLED=false` in `settings.ini`. Incoming translation stays on.

**While hosting multiplayer, incoming translations do not use the usual format, or do not
appear at all**
: That is how it works. Anything put in the host's chat box reaches everyone, so incoming
  translations go out as a relay line, all languages on one line
  ([Relaying while you host](#relaying-while-you-host)). Your own language is among the
  relay targets by default, so you read it from that line.
  If you turned the relay off, or removed your language from `DRGT_RELAY_TARGETS`,
  nothing is shown, so set `DRGT_OVERLAY_ENABLED=true` in `settings.ini` to get a small
  window instead. It appears only when a translation arrives and hides after 12 seconds
  (`DRGT_OVERLAY_HIDE_AFTER`). The game's display mode has to be
  "Windowed (Fullscreen)" for it to stay in front. Its ✕ button and Esc only hide the
  window; translation keeps running, and the window comes back with the next
  translation. What you type in its input box is sent like chat typed in the game:
  the original first, then the translation.

**When someone else in the room also uses DRGTranslate, the same translation shows up twice**
: That is how it works. One line is the translation that person sends, the other is the
  host's relay. Everyone picks their own languages, and a dwarf whose language that person
  does not translate into can only read the relay, so both are sent.
  If it bothers you, have the one who is not hosting set `DRGT_OUTGOING_ENABLED=false` in
  `settings.ini`, and only the relay is left (set it back when that person hosts, or when
  the host has the relay turned off).
  If there is also a line that looks like a translation of a translation, one of you is on
  v0.8.5 or older. Update both.

---

## Things to be aware of

- UE4SS works outside Deep Rock Galactic's official mod management (mod.io). Install it
  at your own risk.
- What you say, once translated and sent, is of course visible to your fellow dwarves.
  Mistranslations are sent just the same.
- **For translation, chat text — including what other players say — is sent to an outside
  service (DeepL / Anthropic / OpenAI).** The people who said it cannot consent to that.
  If you would rather it did not leave your PC, use `openai` with `DRGT_OPENAI_BASE_URL`
  pointed at a local LLM.
- Chat text is also stored in `cache.json` (next to the exe). Set
  `DRGT_CACHE_ENABLED=false` in `settings.ini` if you do not want that.
- `claude` and `openai` are pay-as-you-go. The API is called only when you actually say
  something.

---

## For developers

| | |
|---|---|
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | How it works, running from source, building the exe, releasing, file layout |
| [docs/INTERNALS.md](docs/INTERNALS.md) | Notes on the DRG-side API that was analysed |

These documents are written in Japanese.

---

## License

The code and documentation in this repository are under the **MIT License**
([LICENSE](LICENSE)).

### About being an unofficial mod

This is an **unofficial fan project with no connection to Ghost Ship Games**. It is not
endorsed, sponsored or affiliated in any way.
"Deep Rock Galactic" and the names and terms from the game are trademarks or works of
Ghost Ship Games; this repository only mentions them as far as is needed to explain
interoperability. No game assets, code or executables are included.

Please read Ghost Ship Games' UGC policy before installing.

### Third-party things this depends on or references

| | License | How it is handled |
|---|---|---|
| [UE4SS](https://github.com/UE4SS-RE/RE-UE4SS) | MIT | **Not bundled.** It is fetched from the official release when it is missing or outdated |
| [DRG-Modding/FSD-Template](https://github.com/DRG-Modding/FSD-Template)<br>[DRG-Modding/Header-Dumps](https://github.com/DRG-Modding/Header-Dumps) | Not stated | No code taken from them. See below |
| DeepL / Anthropic / OpenAI | Their own terms of service | You bring your own API key. Following their terms is your responsibility |

The function signatures and struct definitions in `docs/INTERNALS.md` were **extracted
directly from the game's own executable** (the procedure is in that document too). The
community repositories above are listed only as a cross-reference used to check the
findings; none of their files were taken.

### Disclaimer

As the MIT License says, there is no warranty. UE4SS operates outside Deep Rock
Galactic's official mod management (mod.io). The author is not responsible for any
problem or account consequence arising from installing or using this.
