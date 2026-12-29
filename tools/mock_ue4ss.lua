-- UE4SS のグローバル API と DRG のオブジェクトを模したテスト用スタブ。
-- 実機を起動せずに mod のロジック（hook・翻訳の往復・表示先の切替）を確認するためのもの。
--
--   lua5.4 tools/mock_test.lua
--
-- 本番の動作には不要なので、ゲームへは配布されない。

local M = {}

M.hooks = {}
M.loops = {}
M.keybinds = {}
M.sent = {}
M.displayed = {}
M.displayed_widget_attempts = 0
M.log = {}
M.echo_queue = {}
M.tick_queue = {}

local function FString(v)
    return setmetatable({ __v = v }, {
        __index = { ToString = function(self) return self.__v end },
        __tostring = function(self) return self.__v end,
    })
end
M.FString = FString

--- RemoteUnrealParam 相当（:get() / :set()）
local function Param(v)
    local p = { __v = v }
    function p:get() return self.__v end
    function p:set(nv) self.__v = nv; M.log[#M.log + 1] = "param:set " .. tostring(nv) end
    return p
end
M.Param = Param

local function make_obj(fields)
    local o = fields or {}
    o.__valid = true
    function o:IsValid() return self.__valid end
    function o:GetFullName() return self.__name or "MockObject" end
    return o
end

--- owner は、持ち主の PlayerController。name が nil なら、名前を読めないゲームを模す
function M.make_player_state(owner, name)
    local state = make_obj({ __name = "FSDPlayerState_0", Owner = owner,
                             PlayerNamePrivate = name and FString(name) or nil })
    -- UE4SS v3.0.1 では、関数が返した文字列を読むとゲームごと落ちる（pcall では止まらない）
    function state:GetPlayerName()
        print("  FAIL 実機なら落ちる: GetPlayerName() を呼んだ")
        os.exit(1)
    end
    return state
end

function M.make_world(opts)
    opts = opts or {}

    local pc = make_obj({ __name = "FSDPlayerController_0" })
    pc.PlayerState = M.make_player_state(pc, opts.player_name or "Kiyo")
    function pc:IsLocalController() return true end
    -- 実機と同じく、Lua から呼んでも Server_NewMessage のフックは発火し、
    -- 送った発言はサーバを経由して自分にも ClientNewMessage で戻ってくる。
    -- 戻りはネットワークを一周するので、次の tick() で届ける。
    function pc:Server_NewMessage(sender, text, sender_type)
        M.sent[#M.sent + 1] = { sender = sender, text = text, type = sender_type }
        local h = M.hooks["/Script/FSD.FSDPlayerController:Server_NewMessage"]
        if h and h.pre then
            h.pre(M.Param(pc), M.Param(M.FString(sender)), M.Param(M.FString(text)),
                  M.Param(sender_type or 0))
        end
        M.echo_queue[#M.echo_queue + 1] = { sender = sender, text = text }
    end

    local players = {}
    for i = 1, (opts.players or 1) do players[i] = make_obj({ __name = "PlayerState_" .. i }) end
    -- names を渡すと、部屋にいる隊員の名前まで読める。渡さなければ、名前を読めないゲームを模す
    if opts.names then
        players = {}
        for i, name in ipairs(opts.names) do players[i] = M.make_player_state(nil, name) end
    end

    local gs = make_obj({ __name = "FSDGameState_0", PlayerArray = players })
    function gs:HasAuthority() return opts.is_host == true end
    function gs:PostGameMessage(text)
        if opts.is_host and #players > 1 then
            error("他の隊員がいるのにホストが PostGameMessage を呼んだ（全員に見えてしまう）")
        end
        M.displayed[#M.displayed + 1] = { via = "gamestate", text = text }
    end

    local hud = make_obj({ __name = "HUD_Chat_C_0" })
    hud["Add Chat Message"] = function(_self, msg)
        M.displayed_widget_attempts = M.displayed_widget_attempts + 1
        M.displayed[#M.displayed + 1] = { via = "widget", text = msg.Msg }
    end

    M.pc, M.gs, M.hud = pc, gs, hud
    return { pc = pc, gs = gs, hud = hud }
end

--- version は真似る UE4SS の世代（"v3" か "v4"）
function M.install(version)
    _G.RegisterHook = function(path, pre, post)
        M.hooks[path] = { pre = pre, post = post }
        return 1, 2
    end

    -- v4 でも非推奨のまま残っている
    _G.LoopAsync = function(interval, fn)
        M.loops[#M.loops + 1] = { api = "LoopAsync", interval = interval, fn = fn }
    end

    if version == "v4" then
        _G.LoopInGameThreadWithDelay = function(interval, fn)
            M.loops[#M.loops + 1] = { api = "LoopInGameThreadWithDelay", interval = interval, fn = fn }
            return #M.loops
        end
        -- v4 では、次のエンジンの tick まで実行されない
        _G.ExecuteInGameThread = function(fn) M.tick_queue[#M.tick_queue + 1] = fn end
    else
        _G.ExecuteInGameThread = function(fn) fn() end
    end

    _G.FindFirstOf = function(name)
        if name == "FSDGameState" then return M.gs end
        if name == "HUD_Chat_C" then return M.hud end
        if name == "FSDPlayerController" then return M.pc end
        return nil
    end

    _G.FindAllOf = function(name)
        if name == "FSDPlayerController" then return { M.pc } end
        return nil
    end

    _G.RegisterKeyBind = function(key, fn) M.keybinds[key] = fn end
    _G.Key = { F9 = "F9" }
end

--- ループを1回分進める。前回までに送った発言の戻りもここで届く
function M.tick()
    local echoes = M.echo_queue
    M.echo_queue = {}
    for _, e in ipairs(echoes) do M.receive(e.sender, e.text, 0) end
    local due = M.tick_queue
    M.tick_queue = {}
    for _, fn in ipairs(due) do fn() end
    for _, l in ipairs(M.loops) do l.fn() end
end

--- 実時間を待つ（bridge の応答を待つため）
function M.sleep(sec)
    local t = os.clock() + sec
    while os.clock() < t do end
end

--- 受信チャットを1件流し込む
function M.receive(sender, text, msg_type)
    local h = M.hooks["/Script/FSD.FSDGameState:ClientNewMessage"]
    assert(h and h.pre, "ClientNewMessage の hook が登録されていない")
    local msg = {
        Sender = FString(sender),
        Msg = FString(text),
        MsgType = msg_type or 0,
    }
    h.pre(Param(M.gs), Param(msg))
end

--- 自分がチャット欄から送信する（戻り値: 実際に送信された本文）
function M.send(sender, text, sender_type)
    M.hooks["/Script/FSD.FSDPlayerState:GetChatSenderType"].pre(Param(M.pc.PlayerState))
    local h = M.hooks["/Script/FSD.FSDPlayerController:Server_NewMessage"]
    assert(h and h.pre, "Server_NewMessage の hook が登録されていない")
    local p_sender = Param(FString(sender))
    local p_text = Param(FString(text))
    local p_type = Param(sender_type or 0)
    h.pre(Param(M.pc), p_sender, p_text, p_type)

    M.receive(sender, text, 0)

    local v = p_text:get()
    return type(v) == "string" and v or v:ToString()
end

return M
