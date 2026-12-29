-- 自分の名前の決め方と、ほかの MOD の発言の見分け方のテスト。通信（ipc.lua）は偽物に差し替えるので、bridge は要らない。
--
--   lua5.4 tools/name_test.lua
--
-- 取り違えると、その隊員の発言が訳されなくなり、自分の発言も訳して送られなくなる。

local here = (arg[0]:match("^(.*)[/\\]") or ".")
package.path = here .. "/?.lua;" .. here .. "/../mod/DRGTranslate/Scripts/?.lua;" .. package.path

local GET_SENDER_TYPE = "/Script/FSD.FSDPlayerState:GetChatSenderType"
local SERVER = "/Script/FSD.FSDPlayerController:Server_NewMessage"
local TEAM = { "Karl", "Molly" }
local mock = require("mock_ue4ss")
mock.install()
require("util").log = function() end

local failures = 0
local function check(cond, label, detail)
    print((cond and "  ok   " or "  FAIL ") .. label
          .. ((not cond and detail) and ("  -> " .. tostring(detail)) or ""))
    if not cond then failures = failures + 1 end
end

--- MOD を読み込み直して、最初の状態から始める。readable が偽なら、名前を読めないゲームを模す
--- names は部屋にいる隊員の名前（渡さなければ、一覧の名前を読めないゲームを模す）。
--- no_chat_box なら、チャット欄のフック（GetChatSenderType）を登録できない
local function start(is_host, readable, names, no_chat_box)
    mock.hooks, mock.loops, mock.sent, mock.displayed = {}, {}, {}, {}
    mock.make_world({ player_name = "Kiyo", is_host = is_host, players = 1 + #TEAM, names = names })
    local register = RegisterHook
    if no_chat_box then
        RegisterHook = function(path, ...)
            if path == GET_SENDER_TYPE then error("no such function") end
            return register(path, ...)
        end
    end
    local g = { requests = {}, names = {} }
    local noop = function() end
    package.loaded["ipc"] = setmetatable({
        connected = true,
        request = function(kind, sender, text) g.requests[#g.requests + 1] = kind .. ":" .. sender .. ":" .. text end,
        send = function(kind, value) if kind == "NAME" then g.names[#g.names + 1] = value end end,
    }, { __index = function() return noop end })
    dofile(here .. "/../mod/DRGTranslate/Scripts/main.lua")
    RegisterHook = register

    --- ゲームが、その PlayerState に対して GetChatSenderType を呼ぶ
    local function call(owner, name)
        mock.hooks[GET_SENDER_TYPE].pre(mock.Param(mock.make_player_state(owner, readable and name or nil)))
    end
    --- 他の隊員の名札。持ち主の PlayerController は、クライアントには無い
    function g.tag(name)
        call({ IsValid = function() return is_host end, IsLocalController = function() return false end }, name)
    end
    function g.own_tag(name) call(mock.pc, name or "Kiyo") end
    --- 宇宙リグに入る。自分の階級の表示で1回、他の隊員の表示で2回ずつ呼ばれる
    function g.enter_lobby(name)
        g.own_tag(name)
        for _, member in ipairs(TEAM) do g.tag(member); g.tag(member) end
    end
    function g.press_tab()
        g.own_tag()
        for _, member in ipairs(TEAM) do g.tag(member) end
    end
    function g.type(text)
        call(mock.pc, "Kiyo")
        if is_host then mock.hooks[SERVER].pre(mock.Param(mock.pc)) end
        if text then mock.receive("Kiyo", text) end
    end
    function g.wait(sec) for _ = 1, sec * 10 do mock.tick() end end
    function g.got()
        local all = table.concat(g.requests, " | ")
        g.requests = {}
        return all
    end
    function g.learned() return table.concat(g.names, ",") end
    return g
end

for _, role in ipairs({ "client", "host" }) do
    print(("-- %s --"):format(role))
    local is_host = role == "host"
    local got

    local g = start(is_host, true)
    g.enter_lobby()
    mock.receive("Molly", "hello everyone")
    g.wait(60)
    mock.receive("Molly", "swarm incoming")
    got = g.got()
    check(got == "in:Molly:hello everyone | in:Molly:swarm incoming",
          "名札が出た直後に話した隊員の発言は、そのあとも受信として訳す", got)
    check(g.learned() == "Kiyo", "その隊員ではなく、自分の名前を覚える", g.learned())
    g.type("了解です")
    got = g.got()
    check(got == "out:Kiyo:了解です", "そのあと自分が打った発言は、待たずに訳して送る", got)
    g.press_tab()
    mock.receive("Molly", "need ammo")
    got = g.got()
    check(got == "in:Molly:need ammo" and g.learned() == "Kiyo", "Tab の一覧を開いた直後も同じ",
          got .. " / " .. g.learned())

    g = start(is_host, true)
    g.tag("Karl")
    mock.receive("Karl", "hi")
    g.wait(3)
    got = g.got()
    check(got == "in:Karl:hi" and g.learned() == "",
          "自分の名前が分かる前に隊員が入ってきて話しても、その隊員を自分と覚えない", got .. " / " .. g.learned())
    g.type()
    mock.receive("Karl", "watch out")
    mock.receive("Kiyo", "了解です")
    got = g.got()
    check(got == "in:Karl:watch out | out:Kiyo:了解です",
          "自分の発言が戻るより先に他の隊員が話しても、最初の発言から訳して送る", got)

    g = start(is_host, true)
    g.own_tag("")
    mock.receive("Karl", "hi")
    g.wait(3)
    got = g.got()
    check(got == "in:Karl:hi" and g.learned() == "", "自分の名前がまだ空のときの名札は、送信の合図にしない",
          got .. " / " .. g.learned())

    g = start(is_host, true)
    g.enter_lobby("Player")
    g.type("了解です")
    got = g.got()
    check(got == "out:Kiyo:了解です", "入室の途中で別の名前が読めても、打ったときの名前を使う", got)

    g = start(is_host, false)
    g.type("了解です")
    g.wait(3)
    got = g.got()
    check(got == "out:Kiyo:了解です", "名前を読めないときは、今までどおり発言から決める", got)

    g = start(is_host, false)
    g.type()
    mock.receive("Karl", "Found nitra\u{200E}\u{200E}")
    mock.receive("Kiyo", "了解です")
    g.wait(3)
    got = g.got()
    check(got == "out:Kiyo:了解です", "そのとき、ほかの人の MOD が送った訳の行が先に届いても、自分の名前を決められる", got)

    -- ほかの MOD の発言
    local room = { "Kiyo", "Karl", "Molly" }
    g = start(is_host, true, room)
    g.enter_lobby()
    g.wait(6)
    mock.receive("100% Bot", "buy a beer")
    mock.receive("", "buy a beer")
    mock.receive("Karl", "swarm incoming")
    got = g.got()
    check(got == "in:Karl:swarm incoming", "部屋にいない名前の発言（ほかの MOD）は訳さず、隊員の発言は訳す", got)
    mock.gs.PlayerArray[4] = mock.make_player_state(nil, "Bosco")
    mock.receive("Bosco", "hi")
    got = g.got()
    check(got == "in:Bosco:hi", "あとから入ってきた隊員の発言も訳す", got)
    mock.gs.PlayerArray[5] = mock.make_player_state(nil, "")
    mock.receive("Lootbug", "hello")
    got = g.got()
    check(got == "in:Lootbug:hello", "名前の読めない隊員がいるあいだは、知らない名前の発言も捨てない", got)

    g = start(is_host, true, room)
    g.enter_lobby()
    g.wait(6)
    -- 自分の PC の MOD が自分の名前で送る。チャット欄を通らないので GetChatSenderType は呼ばれない
    if is_host then mock.hooks[SERVER].pre(mock.Param(mock.pc)) end
    mock.receive("Kiyo", "ビールを買おう")
    got = g.got()
    check(got == "", "自分の PC のほかの MOD が自分の名前で送った行を、自分の発言として訳さない", got)
    g.type("了解です")
    got = g.got()
    check(got == "out:Kiyo:了解です", "そのあと自分がチャット欄から打った発言は訳す", got)

    for _, sender in ipairs({ "[Lv100] Karl", "Karl~nya" }) do mock.receive(sender, "need ammo") end
    got = g.got()
    check(got == "in:[Lv100] Karl:need ammo | in:Karl~nya:need ammo", "名前を飾る MOD を使う隊員の発言は訳す", got)
    g = start(is_host, true, { "Kiyo", "Bo" })
    mock.receive("Bot", "buy a beer")
    mock.receive("Bo", "hi")
    got = g.got()
    check(got == "in:Bo:hi", "短い名前は、完全に同じときだけ隊員とみなす", got)

    -- 翻訳が OFF のあいだに入室しても、自分の名前は覚える
    g = start(is_host, true, room)
    mock.keybinds["F9"]()
    g.enter_lobby()
    g.type("了解です")
    got = g.got()
    check(got == "" and g.learned() == "Kiyo", "OFF のあいだも名前は覚え、発言は訳さない", got .. " / " .. g.learned())
    mock.keybinds["F9"]()
    mock.receive("Kiyo", "OFF のあいだの発言")
    got = g.got()
    check(got == "", "OFF のあいだに打った合図は、ON に戻しても残らない", got)

    if is_host then
        -- 自分の名札が作られた直後に、自分の PC の MOD が自分の名前で送る（入室時のあいさつなど）
        g = start(is_host, true, room)
        for _, show in ipairs({ g.enter_lobby, g.press_tab }) do
            show()
            g.wait(1)
            mock.hooks[SERVER].pre(mock.Param(mock.pc))
            mock.receive("Kiyo", "こんにちは")
        end
        got = g.got()
        check(got == "", "ホストでは、名札や Tab の一覧の直後でも、MOD の行を自分の発言としない", got)

        g = start(is_host, true, room, true)
        mock.hooks[SERVER].pre(mock.Param(mock.pc))
        mock.receive("Kiyo", "了解です")
        g.wait(3)
        got = g.got()
        check(got == "out:Kiyo:了解です", "チャット欄のフックを登録できないときは、送信のフックを合図にする", got)
    end
end

print()
print(failures == 0 and "ALL PASS" or (failures .. " 件 FAIL"))
os.exit(failures == 0 and 0 or 1)
