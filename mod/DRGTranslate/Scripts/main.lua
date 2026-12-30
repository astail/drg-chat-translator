-- =====================================================================
--  DRGTranslate  -  Deep Rock Galactic チャット自動翻訳 (UE4SS Lua mod)
--
--  受信: AFSDGameState::ClientNewMessage(FFSDChatMessage&)
--        → 訳文を自分にだけローカル表示する
--  送信: AFSDPlayerController::Server_NewMessage(FString,FString,EChatSenderType)
--        → 原文はそのまま流し、訳文が届いたら2通目として送る
--
--  どちらも UE4SS の RegisterHook（/Script/ 始まりなので pre コールバック）で捕まえる。
--
--  翻訳そのものはローカル常駐プロセス(bridge/drg_bridge.py)が担当し、
--  %APPDATA%\DRGTranslate 配下のテキストファイル経由でやり取りする。
-- =====================================================================

local Cfg = require("config")
local U   = require("util")
local IPC = require("ipc")

local MOD_VERSION = "0.8.7"
local LOCAL_SEND_WINDOW_MS = 5000
local OWN_ECHO_TTL_MS = 30000
-- ホストのとき、チャット欄の合図（GetChatSenderType）から送信（Server_NewMessage）までの間。
-- チャット欄は続けて呼ぶので、ふつうは 0。あいだにポーリングが1回入っても取りこぼさないだけにする
local CHAT_BOX_SEND_MS = 100
-- 中継行で訳と訳の間に入る区切り。bridge の DRGT_RELAY_SEPARATOR の既定値と同じ
local RELAY_SEPARATOR = " / "
-- MOD が送る訳の行（自分の発言の訳と中継行）の末尾に付ける印。画面には出ない文字
-- （LEFT-TO-RIGHT MARK）を2つ。同じ部屋で DRGTranslate を使うほかの人の MOD は、これで訳の行だと
-- 分かり、もう一度訳さずに済む。違う版どうしでも見分けるので、変えないこと
local TRANSLATION_MARK = "\u{200E}\u{200E}"
local SEEN_SENDER_TTL_MS = 120000
-- チャット欄に直接足した行を出しておく時間
local LOCAL_LINE_MS = 8000
-- 名前がまだ分からないとき、自分が打った直後に届いた発言を「自分の発言か」決めるまで待つ時間。
-- 自分の発言の戻りより先に他の隊員の発言が届くことがあるので、この間に届いた発言の
-- 送信者が1人だけのときに限って、その人を自分とみなす
local NAME_DECIDE_MS = 2000

local UEHelpers = nil
pcall(function() UEHelpers = require("UEHelpers") end)

local State = {
    enabled        = Cfg.enabled,
    now            = 0,
    pc             = nil,
    gs             = nil,
    player_name    = nil,
    sending        = false,
    own_sent       = {},
    seen_senders   = {},
    last_alive_at  = 0,
    local_sends    = {},
    -- GetChatSenderType のフックを登録できたか。できていれば、送信の合図はそちらだけで取る
    chat_box_hooked = false,
    -- ホストのとき、自分の GetChatSenderType が最後に呼ばれた時刻（送信のフックが続けば合図にする）
    chat_box_at    = nil,
    -- 診断用の SIMSAY で発言させた名前。部屋にいなくても隊員として扱う
    sim_names      = {},
    display_ok     = nil,
    display_reason = "",
    relay_queue    = {},
    last_relay_at  = 0,
    -- 名前が分からないときに、自分の発言かを決めるまで持っておく発言と、決める時刻
    name_candidates = nil,
    name_decide_at  = 0,
}

U.set_debug(Cfg.debug)

local function is_valid(obj)
    if obj == nil then return false end
    local ok, v = pcall(function() return obj:IsValid() end)
    return ok and v == true
end

--- 判定できないものは「自分のではない」とみなす。
local function is_local_controller(pc)
    if not is_valid(pc) then return false end
    local ok, r = pcall(function() return pc:IsLocalController() end)
    return ok and r == true
end

--- チャットを送れる PlayerController か。
local function is_chat_capable_pc(o)
    if not is_valid(o) then return false end
    local ok, name = pcall(function() return o:GetFullName() end)
    if ok then
        local s = U.tostr(name)
        if s:find("Default__", 1, true) then return false end
        if s:find("StartMenu", 1, true) then return false end
    end
    local okc, cls = pcall(function() return o:GetClass():GetFullName() end)
    if okc and U.tostr(cls):find("StartMenu", 1, true) then return false end
    return is_local_controller(o)
end

local function get_pc()
    if is_chat_capable_pc(State.pc) then return State.pc end
    State.pc = nil

    local ok, all = pcall(FindAllOf, "FSDPlayerController")
    if ok and all then
        for _, o in ipairs(all) do
            if is_chat_capable_pc(o) then
                State.pc = o
                return o
            end
        end
    end

    if UEHelpers and UEHelpers.GetPlayerController then
        local ok2, found = pcall(UEHelpers.GetPlayerController)
        if ok2 and is_chat_capable_pc(found) then
            State.pc = found
            return found
        end
    end
    return nil
end

local function get_gamestate()
    if is_valid(State.gs) then return State.gs end
    State.gs = nil
    local ok, found = pcall(FindFirstOf, "FSDGameState")
    if ok and is_valid(found) then
        State.gs = found
        return found
    end
    return nil
end

--- ホスト(リッスンサーバ)かどうか。判定できない場合はホスト扱いにする
local function is_authority(actor)
    if not is_valid(actor) then return true end
    local ok, r = pcall(function() return actor:HasAuthority() end)
    if ok and type(r) == "boolean" then return r end
    return true
end

--- 自分がホストか。上の is_authority と違い、判定できなければ false を返す。
local function is_host()
    local gs = get_gamestate()
    if not is_valid(gs) then return false end
    local ok, r = pcall(function() return gs:HasAuthority() end)
    return ok and r == true
end

--- ロビーの人数。読めなければ -1。
local function player_count()
    local gs = get_gamestate()
    if not is_valid(gs) then return -1 end
    local ok, arr = pcall(function() return gs.PlayerArray end)
    if not ok or arr == nil then return -1 end
    local ok2, n = pcall(function() return #arr end)
    if not ok2 or type(n) ~= "number" then
        ok2, n = pcall(function() return arr:GetArrayNum() end)
    end
    if ok2 and type(n) == "number" then return n end
    return -1
end

--- 部屋にいる隊員の名前の一覧。1人でも読めない人がいれば nil を返す。
--- gs は、フックの Context で渡された（今まさに関数を呼ばれている）GameState を使う。
--- ⚠ 名前は GetPlayerName() では読まない。UE4SS v3.0.1 では、関数が返した文字列を読むと落ちる
local function dwarf_names(gs)
    local ok, names = pcall(function()
        local players = gs.PlayerArray
        local count = #players
        if count < 1 then return nil end
        local found = {}
        for i = 1, count do
            local state = players[i]
            if not is_valid(state) then return nil end
            local name = U.trim(state.PlayerNamePrivate:ToString())
            if name == "" then return nil end
            found[name] = true
        end
        return found
    end)
    return ok and names or nil
end

--- 人の発言か。チャット欄から打つと、送信者名はその隊員の名前になる。ほかの MOD は
--- Server_NewMessage に好きな送信者名を渡せるので、部屋にいない名前なら MOD の発言とみなす。
--- 名前を飾る MOD（"[Lv100] Karl" など）を使う人の発言を捨てないように、隊員の名前を含んでいれば
--- よい。短い名前はほかの言葉に紛れるので、完全に同じときだけ
--- 一覧を読めないときは、人の発言を捨てないように true を返す。
--- MOD が隊員の名前で送った行は、受け取る側では見分けられない
local function is_dwarf(gs, sender)
    local names = dwarf_names(gs)
    if names == nil then return true end
    sender = U.trim(sender)
    if names[sender] or State.sim_names[sender] then return true end
    for name in pairs(names) do
        if U.utf8_len(name) >= 3 and sender:find(name, 1, true) then return true end
    end
    return false
end

--- 自分の名前。キャッシュを読むだけで UObject には触らない。
local function get_player_name()
    return State.player_name or ""
end

--- クライアントから NetMulticast を呼ぶとローカルでしか実行されないため、クライアントのとき限定で安全に使える。
local function display_via_gamestate(text)
    local gs = get_gamestate()
    if not gs then return false end
    U.dbg("PostGameMessage: %s", text)
    local ok, err = pcall(function() gs:PostGameMessage(text) end)
    if not ok then U.dbg("PostGameMessage failed: %s", tostring(err)) end
    return ok
end

--- チャットウィジェットに直接1行足す（表示はこの PC だけ）。
--- HUD_Chat_C は設計図のぶんも見つかるので、画面に出ているもの（/Engine/Transient の下）にだけ書く。
--- ゲームは時刻の無い行を古い発言とみなしてすぐ消すので、足す間だけ FadeTime を負にして、
--- 少し置いてから FadeOut を戻して消えるようにする
local function display_via_widget(text)
    local found, huds = pcall(FindAllOf, "HUD_Chat_C")
    if not found or not huds then return false end
    local shown = false
    for _, hud in ipairs(huds) do
        local ok, err = pcall(function()
            if not hud:IsValid() or not hud:GetFullName():find("/Engine/Transient", 1, true) then return end
            local fade = hud.FadeTime
            hud.FadeTime = -1.0
            local added, why = pcall(function()
                hud["Add Chat Message"](hud, { MsgType = 1, Sender = "", SenderType = 0, Msg = text })
            end)
            hud.FadeTime = fade
            if not added then error(why) end
            shown = true
            local list = hud.ChatMessages
            local line = list:GetChildAt(list:GetChildrenCount() - 1)
            ExecuteWithDelay(LOCAL_LINE_MS, function()
                U.in_game_thread(function()
                    if line:IsValid() then line.FadeOut = 0.5 end
                end)
            end)
        end)
        if not ok then U.dbg("chat widget failed: %s", tostring(err)) end
    end
    return shown
end

--- ゲーム内に表示できたかを bridge に知らせる（変わったときだけ）。
--- reason は出さなかった理由。"host" は同僚がいるホストなので出さない（設計どおりで、失敗ではない）
local function report_display(ok, reason)
    reason = reason or ""
    if State.display_ok ~= ok or State.display_reason ~= reason then
        State.display_ok = ok
        State.display_reason = reason
        IPC.send("DISPLAY", ok and "ok" or "fail", reason)
    end
end

local function display_line(text)
    if text == nil or text == "" then return false end

    local mode = Cfg.display.strategy
    if mode == "off" then
        report_display(false)
        return true
    end
    if mode == "gamestate" then
        local ok = display_via_gamestate(text)
        report_display(ok)
        return ok
    end
    if mode == "widget" then
        local ok = display_via_widget(text)
        report_display(ok)
        return ok
    end

    local gs = get_gamestate()
    local host = true
    if gs then host = is_authority(gs) end
    U.dbg("display auto: gamestate=%s host=%s", tostring(gs ~= nil), tostring(host))

    if gs and not host then
        if display_via_gamestate(text) then
            report_display(true)
            return true
        end
    end

    if host and gs and player_count() == 1 then
        if display_via_gamestate(text) then
            report_display(true)
            return true
        end
    end

    if host and Cfg.display.host_broadcast_fallback then
        if display_via_gamestate(text) then
            report_display(true)
            return true
        end
    end

    report_display(false, host and "host" or "")
    if host then
        U.log_once("display", "You are hosting with other dwarves around, so incoming translations are "
              .. "not shown in the incoming format (anything a host puts in the chat box "
              .. "reaches everyone, so the translations go out together as relay lines "
              .. "instead). Your own language is among the relay targets by default, so "
              .. "you can read them there. If you turned the relay off, or dropped your "
              .. "language from DRGT_RELAY_TARGETS, set DRGT_OVERLAY_ENABLED=true in "
              .. "settings.ini to show them in the small overlay window")
    end
    return false
end

--- 送った発言と戻りは、印を除いた文面で比べる。印がゲームの途中で消されていたら、自分が流した
--- 中継行だと分からず、また訳して中継し、止まらなくなるため
local function own_key(text)
    return (text:gsub(TRANSLATION_MARK, ""))
end

--- MOD が送った発言を覚えておく。サーバを経由して自分にも戻ってくるので、それを弾くため。
--- 同じ文面を何度送っても区別できるよう、1回の送信ごとに1件ずつ持つ。
local function remember_own(text, sender)
    if text == nil or text == "" then return end
    text = own_key(text)
    local list = State.own_sent[text] or {}
    list[#list + 1] = { sender = sender or "", expires_at = State.now + OWN_ECHO_TTL_MS }
    State.own_sent[text] = list
end

--- 送信に失敗したので、直前に覚えた1件を取り消す。
local function forget_own(text)
    text = own_key(text)
    local list = State.own_sent[text]
    if not list then return end
    table.remove(list)
    if #list == 0 then State.own_sent[text] = nil end
end

--- MOD が送った発言の戻りか。当たったら1件を消費する（1回の送信で戻りは1回だけ）。
--- 文面が同じでも、送信者が別の隊員なら戻りではない（その人の発言として扱う）。
local function take_own_echo(sender, text)
    text = own_key(text)
    local list = State.own_sent[text]
    if not list then return false end
    local me = get_player_name()
    for i, e in ipairs(list) do
        if e.expires_at > State.now
                and (e.sender == "" or e.sender == sender or (me ~= "" and sender == me)) then
            table.remove(list, i)
            if #list == 0 then State.own_sent[text] = nil end
            return true
        end
    end
    return false
end

--- 自分が打った合図（on_chat_box_send）が残っていれば、古いものから1つ消費して true を返す。
local function take_local_send()
    while #State.local_sends > 0 do
        local at = table.remove(State.local_sends, 1)
        if at and (State.now - at) <= LOCAL_SEND_WINDOW_MS then return true end
    end
    return false
end

--- 訳の行に印を付ける。空なら空のまま返す。
--- ⚠ 自分や他の隊員が打った原文には付けないこと（付けると、相手の MOD で訳されなくなる）
local function mark_translation(text)
    if text == nil or text == "" then return "" end
    return text .. TRANSLATION_MARK
end

local function is_marked_translation(text)
    return text:sub(-#TRANSLATION_MARK) == TRANSLATION_MARK
end

local function send_chat(sender, text, sender_type)
    if text == nil or text == "" then return false end
    local pc = get_pc()
    if not pc then
        U.log("Could not send: no PlayerController found")
        return false
    end
    if sender == nil or sender == "" then sender = get_player_name() end

    U.dbg("send: calling Server_NewMessage sender=%s text=%s", sender, text)
    remember_own(text, sender)
    State.sending = true
    local ok, err = pcall(function()
        pc:Server_NewMessage(sender, text, sender_type or 0)
    end)
    State.sending = false
    U.dbg("send: returned from the call")

    if not ok then
        U.log("Server_NewMessage call failed (err type=%s): %s", type(err), tostring(err))
        local okc, cls = pcall(function() return pc:GetClass():GetFullName() end)
        U.log("  called on: %s", okc and U.tostr(cls) or "unknown class")
        U.log("  arguments: sender=%q text=%q type=%s",
              tostring(sender), tostring(text), tostring(sender_type or 0))
        forget_own(text)
        return false
    end
    U.dbg("sent: %s", text)
    return true
end

--- 行頭の "Karl: " から名前を取り出す。無ければ nil。
local function quoted_sender(text)
    local name = text:match("^([^:]+):%s")
    if name == nil then return nil end
    name = U.trim(name)
    if name == "" or U.utf8_len(name) > 32 then return nil end
    return name
end

--- 1行を全員に流す。ゲームスレッドから呼ぶこと。
local function broadcast_relay(text)
    if text == nil or text == "" then return false end

    if Cfg.host_relay.method == "gamemsg" then
        text = mark_translation(text)
        remember_own(text, "")
        return display_via_gamestate(text)
    end

    local original = quoted_sender(text)
    local sender = get_player_name()
    if original and (Cfg.host_relay.sender == "original" or sender == "") then
        sender = original
        text = text:gsub("^[^:]+:%s*", "", 1)
    end
    return send_chat(sender, mark_translation(text), 0)
end

--- 他人（別のホスト）が流した中継行か。v0.8.5 までの版は印を付けずに流すので、形で見分ける。
--- 中継行は「発言者名: 訳 / 訳 / 訳」の形でホストの名前で届く。行頭の名前が少し前に
--- 喋った人で、かつ本文が複数の訳を区切りでつないだものだけを中継行とみなす。
--- 区切りを見ないと「Karl: 了解」のような普通の返事まで捨ててしまう。
local function is_relay_line(sender, text)
    local original = quoted_sender(text)
    if original == nil or original == sender then return false end
    local expires_at = State.seen_senders[original]
    if expires_at == nil or expires_at <= State.now then return false end
    return text:find(RELAY_SEPARATOR, 1, true) ~= nil
end

--- 中継行を順番待ちに入れる。1行ずつ間隔を空けて送るため、ここでは送らない。
local function queue_relay(lines)
    if not State.enabled then return end
    U.log_once("relay", "Relaying as host (translations of what others say go to everyone's chat). "
          .. "To stop, set DRGT_RELAY_ENABLED=false in settings.ini")
    local max_queue = Cfg.host_relay.max_queue or 12
    for _, line in ipairs(lines) do
        if line ~= "" then
            State.relay_queue[#State.relay_queue + 1] = line
        end
    end
    while #State.relay_queue > max_queue do
        table.remove(State.relay_queue, 1)
    end
end

local function pump_relay()
    if #State.relay_queue == 0 then return end
    if not State.enabled then
        State.relay_queue = {}
        return
    end
    local interval = Cfg.host_relay.interval_ms or 700
    if (State.now - State.last_relay_at) < interval then return end
    State.last_relay_at = State.now
    local line = table.remove(State.relay_queue, 1)
    U.in_game_thread(function() broadcast_relay(line) end)
end

--- 自分の発言として bridge に渡し、訳が返ったら2通目として送る。
--- 訳すかどうか（ON/OFF・翻訳元の言語・短すぎる発言・/ などで始まる発言）は
--- bridge が settings.ini に従って決める。訳さないときは空の結果が返る
local function request_outgoing(sender, text)
    U.dbg("outgoing detected: %s", text)
    IPC.request("out", sender, text, function(_, outtext)
        if outtext == "" then return end
        U.in_game_thread(function() send_chat(sender, mark_translation(outtext), 0) end)
    end)
end

--- 他の隊員の発言として訳す。ゲームスレッドから呼ぶこと（ホストかを UObject に聞くため）。
--- 受信を訳すか・中継するかは bridge が settings.ini に従って決める
--- （DRGT_INCOMING_ENABLED / DRGT_RELAY_ENABLED）。ここでは「ホストか」だけを伝える
local function request_incoming(sender, text)
    local relay = is_host() and player_count() ~= 1
    U.dbg("incoming: [%s] %s (relay=%s)", sender, text, tostring(relay))
    IPC.request("in", sender, text, function(_, outtext, relay_lines)
        U.in_game_thread(function()
            if outtext ~= "" then display_line(outtext) end
        end)
        if relay_lines and #relay_lines > 0 then queue_relay(relay_lines) end
    end, nil, relay)
end

--- 名前が分かっているときの振り分け。自分の名前の発言は、実際に自分が打った合図
--- （on_chat_box_send）が残っているときだけ自分の発言とみなす。名前だけで決めると、
--- 同じ名前の隊員の発言まで自分の発言として訳して送ってしまう
local function route_message(sender, text)
    local me = get_player_name()
    if me ~= "" and sender == me then
        if take_local_send() then
            request_outgoing(sender, text)
        else
            -- 自分の名前なのに合図が無い: 同じ名前の隊員か、合図の期限を過ぎて届いた
            -- 自分の発言。どちらか決められないので何もしない
            U.dbg("same name as you but you did not just send, ignoring: %s", text)
        end
        return
    end
    request_incoming(sender, text)
end

--- 候補の送信者が1人だけならその名前を、そうでなければ nil を返す。
local function single_sender(candidates)
    local only = nil
    for _, c in ipairs(candidates) do
        if c.sender == "" or (only ~= nil and c.sender ~= only) then return nil end
        only = c.sender
    end
    return only
end

local function learn_name(name)
    State.player_name = name
    IPC.send("NAME", name)
    U.dbg("your name: %s", name)
end

--- 名前が分からないときに集めた発言から、自分を決めて振り分ける。ゲームスレッドから呼ぶ。
--- 送信者が1人だけならそれが自分。複数いたら（自分の戻りより先に他の隊員の発言が
--- 届いた）どれが自分か分からないので、名前は覚えず、すべて他の隊員の発言として扱う。
--- 取り違えると、その隊員の発言を自分の発言として訳し、その人の名前で送ってしまう
local function decide_name(candidates)
    if get_player_name() == "" then
        local only = single_sender(candidates)
        if only == nil then
            U.dbg("could not tell which message was yours (%d messages), not learning your name yet",
                  #candidates)
            for _, c in ipairs(candidates) do request_incoming(c.sender, c.text) end
            return
        end
        learn_name(only)
    end
    -- 候補を集め始めたときに合図を1つ使っているので、自分の最初の発言にはそれを当てる
    local me, used = get_player_name(), false
    for _, c in ipairs(candidates) do
        if c.sender == me and not used then
            used = true
            request_outgoing(c.sender, c.text)
        else
            route_message(c.sender, c.text)
        end
    end
end

--- 集めた候補の決め時が来ていれば、ゲームスレッドで決める。ポーリングループから呼ぶ。
local function pump_name_candidates()
    if State.name_candidates == nil or State.now < State.name_decide_at then return end
    local candidates = State.name_candidates
    State.name_candidates = nil
    U.in_game_thread(function() decide_name(candidates) end)
end

local function on_incoming(Context, MsgParam)
    if not State.enabled then return end
    if not IPC.connected then return end

    local ok, err = pcall(function()
        local msg    = MsgParam:get()
        local text   = U.trim(U.tostr(msg.Msg))
        local sender = U.tostr(msg.Sender)
        local mtype  = tonumber(msg.MsgType) or 0

        if text == "" then return end
        if mtype ~= 0 and not Cfg.incoming.translate_game_messages then return end

        if take_own_echo(sender, text) then return end

        if is_marked_translation(text) or is_relay_line(sender, text) then
            U.dbg("already a translation, not translating: %s", text)
            return
        end
        if mtype == 0 and not is_dwarf(Context:get(), sender) then
            U.log_once("not a dwarf: " .. sender, "Ignoring chat lines from %q: no dwarf here has "
                  .. "that name, so another mod is probably posting them", sender)
            return
        end
        if sender ~= "" then
            State.seen_senders[sender] = State.now + SEEN_SENDER_TTL_MS
        end

        if get_player_name() ~= "" then
            route_message(sender, text)
            return
        end

        -- 名前がまだ分からない（on_chat_box_send で読めなかった）。自分が打った直後（合図が残っている）
        -- なら、この発言は自分の発言の戻りかもしれないが、戻りより先に他の隊員の発言が届くこともある。
        -- すぐには決めず、しばらく集めてから decide_name で決める
        if State.name_candidates ~= nil then
            State.name_candidates[#State.name_candidates + 1] = { sender = sender, text = text }
            return
        end
        if take_local_send() then
            State.name_candidates = { { sender = sender, text = text } }
            State.name_decide_at = State.now + NAME_DECIDE_MS
            return
        end
        request_incoming(sender, text)
    end)

    if not ok then U.dbg("on_incoming error: %s", tostring(err)) end
end

--- チャット欄が、送信する直前に自分の PC で呼ぶ関数（Enter を押し、空でないときだけ）。
--- クライアントのとき Server_NewMessage はホストの PC でしか実行されず、on_outgoing が
--- 発火しないので、こちらを「自分が今送った」合図にする。
---
--- ゲームは、名札（宇宙リグの隊員の表示・Tab の一覧）を作るときにも、そこに出す隊員それぞれの
--- PlayerState に対してこれを呼ぶ。区別しないと、そのあとに話した隊員を自分と取り違えるので、
--- 他の隊員の分は無視する。自分の名札でも呼ばれるので、ホストでは、すぐあとに送信のフック
--- （on_outgoing）が続いたときだけ合図にする。クライアントでは送信のフックが発火せず見分けられない。
--- 自分の名前もここで読む（翻訳が OFF のあいだも。名前が無いと、オーバーレイから打った文が
--- 空の送信者名で届き、相手の MOD に捨てられる）。PlayerState は今まさに関数を呼ばれているので、
--- 辿って探したものと違って、消えている心配が無い。
--- ⚠ 名前は GetPlayerName() では読まない。UE4SS v3.0.1 では、関数が返した文字列を読むと落ちる
local function on_chat_box_send(Context)
    local ok, name = pcall(function()
        local state = Context:get()
        -- 持ち主は、他の隊員の分だと、クライアントでは無く、ホストでは自分の PC で操作していない
        if not is_local_controller(state.Owner) then return "" end
        return state.PlayerNamePrivate:ToString()
    end)
    if ok then
        if name == "" then return end
        if name ~= get_player_name() then learn_name(name) end
    end
    if not State.enabled then return end
    if is_host() then
        State.chat_box_at = State.now
        return
    end
    State.local_sends[#State.local_sends + 1] = State.now
end

--- 自分の PC から発言が送られた（発火するのはホストのときだけ）。ほかの MOD が送った行でも
--- 発火するので、チャット欄のフック（on_chat_box_send）の直後のときだけ「自分が打った」合図にする。
--- そのフックを登録できなかったときは、いつも合図にする。
--- ⚠ このフックでは FString 引数(Sender/Text)に絶対に触らないこと。
local function on_outgoing(Context)
    if State.sending then return end
    if not State.enabled then return end

    local ok, err = pcall(function()
        local pc = Context:get()
        if not is_local_controller(pc) then return end
        State.pc = pc
        if State.chat_box_hooked then
            local at = State.chat_box_at
            State.chat_box_at = nil
            if at == nil or State.now - at > CHAT_BOX_SEND_MS then return end
        end
        State.local_sends[#State.local_sends + 1] = State.now
    end)

    if not ok then U.dbg("on_outgoing error: %s", tostring(err)) end
end

--- 期限切れの「自分が送った文」と「最近見かけた発言者」を捨てる
local function gc_own_sent()
    for text, list in pairs(State.own_sent) do
        for i = #list, 1, -1 do
            if State.now > list[i].expires_at then table.remove(list, i) end
        end
        if #list == 0 then State.own_sent[text] = nil end
    end
    while #State.local_sends > 0
            and (State.now - (State.local_sends[1] or 0)) > LOCAL_SEND_WINDOW_MS do
        table.remove(State.local_sends, 1)
    end
    for name, expires_at in pairs(State.seen_senders) do
        if State.now > expires_at then State.seen_senders[name] = nil end
    end
end

-- オーバーレイの入力欄から打った文。3番目の項目が "1" なら、その文の訳
IPC.on("SAY", function(fields)
    local text = fields[2] or ""
    if text == "" then return end
    if fields[3] == "1" then text = mark_translation(text) end
    U.in_game_thread(function() send_chat(get_player_name(), text, 0) end)
end)

-- NOTE の本文はそのままゲーム内に出る。ゲームの言語によっては日本語などのフォントが
-- 無いので、送る側（bridge）は英数字で書くこと
IPC.on("NOTE", function(fields)
    local text = fields[2] or ""
    if text ~= "" then
        U.in_game_thread(function() display_line(text) end)
    end
end)

IPC.on("HELLO", function(fields)
    local bridge_version = fields[2] or "?"
    U.log("bridge version = %s", bridge_version)
    if bridge_version ~= MOD_VERSION then
        U.log("!! Version mismatch: bridge %s / MOD %s. Run the setup again to update the MOD",
              bridge_version, MOD_VERSION)
    end
end)

-- 診断用のハンドラ。config.lua の debug が真のときだけ登録する（配布した状態では存在しない）。
-- SIMSAY は IPC の行から拾った送信者名と本文で実際に Server_NewMessage を呼ぶので、
-- 登録そのものを debug の中に閉じ込めておく。
if Cfg.debug then

--- いまの状態をログに出す。
IPC.on("DIAG", function()
    U.in_game_thread(function()
        local gs = get_gamestate()
        local pc = get_pc()
        U.log("DIAG: gamestate=%s pc=%s host=%s players=%s name=%q enabled=%s queue=%d",
              tostring(is_valid(gs)), tostring(pc ~= nil), tostring(is_host()),
              tostring(player_count()), get_player_name(),
              tostring(State.enabled), #State.relay_queue)
    end)
end)

--- 診断用。Server_NewMessage を「自分で呼んだ」印を付けずに叩く。自分の名前なら自分が打った合図も
--- 立て、ほかの名前なら隊員とみなすので、チャット欄から打ったときと同じように訳される。
IPC.on("SIMSAY", function(fields)
    local text = fields[2] or ""
    if text == "" then return end
    local sender = fields[3]
    if sender == nil or sender == "" then sender = get_player_name() end
    U.in_game_thread(function()
        local pc = get_pc()
        if not pc then
            U.log("SIMSAY: no PlayerController found")
            return
        end
        U.log("SIMSAY: sender=%q text=%q", sender, text)
        if sender == get_player_name() then
            State.local_sends[#State.local_sends + 1] = State.now
        else
            State.sim_names[U.trim(sender)] = true
        end
        local ok, err = pcall(function()
            pc:Server_NewMessage(sender, text, 0)
        end)
        if not ok then U.log("SIMSAY failed: %s", tostring(err)) end
    end)
end)

end

local function safe_hook(path, pre_cb, post_cb)
    local ok, a = pcall(RegisterHook, path, pre_cb, post_cb)
    if ok then
        U.log("hook registered: %s", path)
        return true
    end
    U.log("!! hook registration failed: %s (%s)", path, tostring(a))
    return false
end

--- 自分だけに知らせる。同僚がいるホストは PostGameMessage を使えない（全員に届く）ので、
--- チャット欄に直接書く
local function notify_self(text)
    if Cfg.display.strategy == "auto" and not Cfg.display.host_broadcast_fallback
            and is_host() and player_count() ~= 1 and display_via_widget(text) then
        return
    end
    display_line(text)
end

local function init()
    U.log("DRGTranslate v%s started", MOD_VERSION)

    IPC.init(Cfg.ipc.dir)
    -- HELLO はつながるたびに送る。起動時に1回だけ送ると、あとから起動した（再起動した）
    -- bridge が to_bridge.txt を空にしたときに消え、版の確認が行われない
    IPC.set_on_connect(function()
        IPC.send("HELLO", MOD_VERSION)
        if State.player_name and State.player_name ~= "" then
            IPC.send("NAME", State.player_name)
        end
    end)

    safe_hook("/Script/FSD.FSDGameState:ClientNewMessage", on_incoming)
    safe_hook("/Script/FSD.FSDPlayerController:Server_NewMessage", on_outgoing)
    State.chat_box_hooked =
        safe_hook("/Script/FSD.FSDPlayerState:GetChatSenderType", on_chat_box_send)

    if type(RegisterKeyBind) == "function" and Key and Cfg.hotkey and Key[Cfg.hotkey.toggle] then
        RegisterKeyBind(Key[Cfg.hotkey.toggle], function()
            State.enabled = not State.enabled
            local s = State.enabled and "ON" or "OFF"
            U.log("Translation %s", s)
            IPC.send("TOGGLE", s)
            U.in_game_thread(function()
                notify_self("[DRGTranslate] Translation " .. s)
            end)
        end)
        U.log("Press %s to toggle translation on and off", Cfg.hotkey.toggle)
    end

    local poll_ms = Cfg.ipc.poll_ms or 100
    U.loop(poll_ms, function()
        State.now = State.now + poll_ms

        IPC.poll()
        IPC.flush()
        pump_relay()
        pump_name_candidates()

        if (State.now - State.last_alive_at) >= 1000 then
            State.last_alive_at = State.now
            IPC.check_alive()
            IPC.beat(MOD_VERSION)
            IPC.expire_pending(State.now)
            -- 同じ一覧をフック（ゲームスレッド）も書き換えるので、片付けもゲームスレッドで行う。
            -- ここで直接呼ぶと同時に書き換わって local_sends に穴が空き、自分の発言が訳されなくなる
            U.in_game_thread(gc_own_sent)
        end
    end)
end

init()
