-- 同じ部屋に DRGTranslate を使う人が2人いるときのテスト。MOD を2つ読み込み、1つのチャットにつなぐ。
-- 通信（ipc.lua）は偽物に差し替えるので、bridge は要らない。
--
--   lua5.4 tools/duo_test.lua
--
-- 相手の MOD が送った訳の行をふつうの発言と取り違えると、訳をもう一度訳し、ホストは中継もしてしまう。

local here = (arg[0]:match("^(.*)[/\\]") or ".")
local scripts = here .. "/../mod/DRGTranslate/Scripts/"

local GET_SENDER_TYPE = "/Script/FSD.FSDPlayerState:GetChatSenderType"
local SERVER = "/Script/FSD.FSDPlayerController:Server_NewMessage"
-- 訳の行の印。版が違っても見分けられるように、main.lua の値が変わったらここで気づく
local MARK = "\u{200E}\u{200E}"

local failures = 0
local function check(cond, label, detail)
    print((cond and "  ok   " or "  FAIL ") .. label
          .. ((not cond and detail) and ("  -> " .. tostring(detail)) or ""))
    if not cond then failures = failures + 1 end
end

--- 偽物の翻訳。どの言語への訳かだけが分かる
local function translate(text, langs)
    local out = {}
    for _, lang in ipairs(langs) do out[#out + 1] = "[" .. lang .. "]" .. text end
    return table.concat(out, " / ")
end

--- MOD を1つ読み込む。グローバルは2つの MOD で混ざらないように分ける。
--- opts.out は自分の発言を訳す言語、opts.relay は中継する言語（ホストのとき）、
--- opts.config は config.lua の設定を書き換える関数
local function join(room, name, is_host, opts)
    local p = { name = name, requests = {}, replies = {}, handlers = {} }
    local env = setmetatable({}, { __index = _G })
    env._G = env
    local noop = function() end
    local loaded = {
        ipc = setmetatable({
            connected = true,
            on = function(kind, fn) p.handlers[kind] = fn end,
            request = function(kind, sender, text, on_result, _, relay)
                p.requests[#p.requests + 1] = kind .. ":" .. sender .. ":" .. text
                p.replies[#p.replies + 1] = function()
                    if kind == "out" then return on_result("ja", translate(text, opts.out), {}) end
                    on_result("ja", "[訳] " .. text,
                              relay and { sender .. ": " .. translate(text, opts.relay) } or {})
                end
            end,
        }, { __index = function() return noop end }),
    }
    function env.require(module)
        if loaded[module] == nil then
            loaded[module] = assert(loadfile(scripts .. module .. ".lua", "t", env))()
        end
        return loaded[module]
    end
    env.require("util").log = noop
    if opts.config then opts.config(env.require("config")) end

    p.mock = assert(loadfile(here .. "/mock_ue4ss.lua", "t", env))()
    p.mock.install(room.ue4ss)
    p.mock.make_world({ player_name = name, is_host = is_host, players = 4 })
    function p.mock.pc:Server_NewMessage(sender, text) room.post(p, sender, text) end
    p.displayed = p.mock.displayed
    assert(loadfile(scripts .. "main.lua", "t", env))()

    --- 自分の名札が作られたときと、チャット欄から打ったときに、ゲームが呼ぶ
    function p.get_sender_type() p.mock.hooks[GET_SENDER_TYPE].pre(p.mock.Param(p.mock.pc.PlayerState)) end
    function p.type(text)
        p.get_sender_type()
        room.post(p, name, text)
    end
    return p
end

--- ホスト（Kiyo）とクライアント（Molly）のいる部屋。どちらも DRGTranslate を使う。
--- nameless なら、2人ともまだ自分の名前を覚えていない。opts.strip なら、印がゲームに消される
local function open_room(ue4ss, opts, nameless)
    local room = { ue4ss = ue4ss, chat = {} }
    local posted, host, client = {}, nil, nil

    --- サーバに発言が届く。Server_NewMessage はホストの PC で実行されるので、誰が送っても
    --- ホストのフックが発火し、クライアントのフックは発火しない
    function room.post(from, sender, text, msg_type)
        local pc = from == host and host.mock.pc
                or { IsValid = function() return true end, IsLocalController = function() return false end }
        host.mock.hooks[SERVER].pre(host.mock.Param(pc))
        if opts.strip then text = text:gsub(MARK, "") end
        posted[#posted + 1] = { sender = sender, text = text, type = msg_type }
    end

    host = join(room, "Kiyo", true, opts)
    client = join(room, "Molly", false, opts)
    room.host, room.client = host, client

    --- 6秒ぶん進める。発言は全員に届き、翻訳は次の回に返る
    function room.run()
        for _ = 1, 60 do
            local lines = posted
            posted = {}
            for _, line in ipairs(lines) do
                room.chat[#room.chat + 1] = line.sender .. "> " .. line.text
                for _, p in ipairs({ host, client }) do
                    p.mock.receive(line.sender, line.text, line.type)
                end
            end
            for _, p in ipairs({ host, client }) do
                local replies = p.replies
                p.replies = {}
                for _, reply in ipairs(replies) do reply() end
                p.mock.tick()
            end
        end
    end

    -- 宇宙リグに入る。名札ができて、2人とも自分の名前を覚える
    if not nameless then
        for _, p in ipairs({ host, client }) do p.get_sender_type() end
        room.run()
    end

    --- チャットに流れた行・それぞれが翻訳を頼んだ発言・クライアントの画面に出た訳
    function room.got()
        table.sort(room.chat)
        local displayed = {}
        for _, d in ipairs(client.displayed) do displayed[#displayed + 1] = d.text end
        return table.concat(room.chat, "\n"), table.concat(host.requests, "\n"),
               table.concat(client.requests, "\n"), table.concat(displayed, "\n")
    end
    return room
end

local function lines(...)
    local all = { ... }
    table.sort(all)
    return table.concat(all, "\n")
end

local THREE = { label = "訳す言語が3つ", out = { "en", "ko", "zh" }, relay = { "en", "ko", "zh" } }
local ONE = { label = "訳す言語が1つだけ", out = { "en" }, relay = { "en" } }

for _, ue4ss in ipairs({ "v4", "v3" }) do
    for _, opts in ipairs({ THREE, ONE }) do
        print(("-- UE4SS %s・%s --"):format(ue4ss, opts.label))

        local text = "ナイトラを見つけた"
        local translated = translate(text, opts.out)

        local room = open_room(ue4ss, opts)
        room.client.type(text)
        room.run()
        local chat, by_host, by_client, displayed = room.got()
        check(chat == lines("Molly> " .. text, "Molly> " .. translated .. MARK,
                            "Kiyo> Molly: " .. translated .. MARK),
              "クライアントが打つと、原文・その人の訳・原文の中継の3行だけが流れる", "\n" .. chat)
        check(by_host == "in:Molly:" .. text, "ホストは、原文だけを訳す（相手の訳の行は訳さない）", by_host)
        check(by_client == "out:Molly:" .. text and displayed == "",
              "クライアントは、中継行を訳さない", by_client .. " / " .. displayed)

        room = open_room(ue4ss, opts)
        room.host.type(text)
        room.run()
        chat, by_host, by_client, displayed = room.got()
        check(chat == lines("Kiyo> " .. text, "Kiyo> " .. translated .. MARK),
              "ホストが打つと、原文とその人の訳の2行だけが流れる", "\n" .. chat)
        check(by_host == "out:Kiyo:" .. text, "ホストは、自分の訳の行の戻りを訳さない", by_host)
        check(by_client == "in:Kiyo:" .. text and displayed == "[訳] " .. text,
              "クライアントは、原文だけを訳して表示する", by_client .. " / " .. displayed)
    end

    print(("-- UE4SS %s・そのほか --"):format(ue4ss))

    -- オーバーレイの入力欄から打つと、原文も訳も bridge から SAY で届く
    local room = open_room(ue4ss, THREE)
    room.client.handlers.SAY({ "SAY", "弾がない" })
    room.client.handlers.SAY({ "SAY", "out of ammo", "1" })
    room.run()
    local chat, by_host = room.got()
    check(by_host == "in:Molly:弾がない" and chat:find("Molly> out of ammo" .. MARK, 1, true) ~= nil,
          "オーバーレイから打った文は、原文だけが相手に訳される", by_host .. "\n" .. chat)
    room = open_room(ue4ss, THREE)
    room.client.handlers.SAY({ "SAY", "弾がない" })
    room.client.mock.tick()
    room.client.mock.receive("Kiyo", "弾がない")
    room.run()
    local _, _, by_client = room.got()
    check(by_client == "in:Kiyo:弾がない", "その戻りより先に、相手が打った同じ文が届いても、相手の発言として訳す", by_client)

    room = open_room(ue4ss, THREE, true)
    room.client.handlers.SAY({ "SAY", "弾がない" })
    room.run()
    _, _, by_client = room.got()
    check(by_client == "", "自分の名前が分からないうちにオーバーレイから打っても、その戻りを訳さない", by_client)

    -- 送れなかった行は戻ってこない。覚えたままだと、同じ文を打ち直したときに戻りと取り違える
    room = open_room(ue4ss, THREE)
    local pc = room.client.mock.pc
    local send = pc.Server_NewMessage
    function pc:Server_NewMessage() error("not sent") end
    room.client.handlers.SAY({ "SAY", "out of ammo", "1" })
    room.run()
    pc.Server_NewMessage = send
    room.client.type("out of ammo")
    room.run()
    _, _, by_client = room.got()
    check(by_client == "out:Molly:out of ammo", "送れなかった訳と同じ文を打ち直しても、自分の発言として訳す", by_client)

    -- 印がゲームに消されても、自分が流した中継行を訳し直さない（訳し直すと、中継が止まらなくなる）
    for _, nameless in ipairs({ false, true }) do
        room = open_room(ue4ss, { out = THREE.out, relay = THREE.relay, strip = true }, nameless)
        room.post(room.client, "Karl", "swarm incoming")
        room.run()
        chat, by_host = room.got()
        check(by_host == "in:Karl:swarm incoming" and #room.chat == 2,
              ("印が消されても、ホストは自分の中継行を訳さない（自分の名前が%s）"):format(
                  nameless and "分からないとき" or "分かっているとき"), by_host .. "\n" .. chat)
    end

    -- 形では見分けられない中継行（訳が1言語だけで、名前が行頭に無い・ゲームの通知として届く）
    for _, setting in ipairs({ { "sender", "original" }, { "method", "gamemsg" } }) do
        room = open_room(ue4ss, { out = ONE.out, relay = ONE.relay, config = function(Cfg)
            Cfg.host_relay[setting[1]] = setting[2]
            Cfg.incoming.translate_game_messages = true
        end })
        function room.host.mock.gs:PostGameMessage(text) room.post(room.host, "", text, 1) end
        room.post(room.client, "Karl", "swarm incoming")
        room.run()
        chat, by_host, by_client = room.got()
        check(by_host == "in:Karl:swarm incoming" and by_client == by_host and #room.chat == 2,
              ("中継の設定が %s=%s でも、中継行を訳さない"):format(setting[1], setting[2]),
              by_host .. " / " .. by_client .. "\n" .. chat)
    end
end

print()
print(failures == 0 and "ALL PASS" or (failures .. " 件 FAIL"))
os.exit(failures == 0 and 0 or 1)
