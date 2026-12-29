-- 自分の名前の決め方のテスト。通信（ipc.lua）は偽物に差し替えるので、bridge は要らない。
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
local function start(is_host, readable)
    mock.hooks, mock.loops, mock.sent, mock.displayed = {}, {}, {}, {}
    mock.make_world({ player_name = "Kiyo", is_host = is_host, players = 1 + #TEAM })
    local g = { requests = {}, names = {} }
    local noop = function() end
    package.loaded["ipc"] = setmetatable({
        connected = true,
        request = function(kind, sender, text) g.requests[#g.requests + 1] = kind .. ":" .. sender .. ":" .. text end,
        send = function(kind, value) if kind == "NAME" then g.names[#g.names + 1] = value end end,
    }, { __index = function() return noop end })
    dofile(here .. "/../mod/DRGTranslate/Scripts/main.lua")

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
end

print()
print(failures == 0 and "ALL PASS" or (failures .. " 件 FAIL"))
os.exit(failures == 0 and 0 or 1)
