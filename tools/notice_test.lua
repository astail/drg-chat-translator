-- F9 の切り替えのお知らせが、同僚がいるホストでも自分にだけ出ることのテスト。bridge は要らない。
--
--   lua5.4 tools/notice_test.lua

local here = (arg[0]:match("^(.*)[/\\]") or ".")
package.path = here .. "/?.lua;" .. here .. "/../mod/DRGTranslate/Scripts/?.lua;" .. package.path

local mock = require("mock_ue4ss")
mock.install("v4")
require("util").log = function() end

local failures = 0
local function check(cond, label, detail)
    print((cond and "  ok   " or "  FAIL ") .. label
          .. ((not cond and detail) and ("  -> " .. tostring(detail)) or ""))
    if not cond then failures = failures + 1 end
end

--- ゲームのチャット欄。live が偽なら、画面に出ていない設計図のほう（ChatMessages が無い）
local function chat_widget(live)
    local w = { lines = {}, FadeTime = 0.75 }
    function w:IsValid() return true end
    function w:GetFullName()
        return live and "HUD_Chat_C /Engine/Transient.GameEngine_1.HUD_Chat"
            or "HUD_Chat_C /Game/UI/MainOnscreenHUD/HUD_Main.HUD_Main_C:WidgetTree.BS_Chat"
    end
    w["Add Chat Message"] = function(self, msg)
        self.lines[#self.lines + 1] = { text = msg.Msg, fade_at_add = self.FadeTime,
                                        IsValid = function() return true end }
    end
    if live then
        w.ChatMessages = {
            GetChildrenCount = function() return #w.lines end,
            GetChildAt = function(_, i) return w.lines[i + 1] end,
        }
    end
    return w
end

local delayed

--- MOD を読み込み直して、F9 を1回押す
local function press_f9(is_host, players, widgets)
    mock.hooks, mock.loops, mock.sent, mock.displayed, mock.tick_queue = {}, {}, {}, {}, {}
    delayed = {}
    mock.make_world({ player_name = "Kiyo", is_host = is_host, players = players })
    _G.FindAllOf = function(name)
        if name == "HUD_Chat_C" then return widgets end
        return nil
    end
    _G.ExecuteWithDelay = function(ms, fn) delayed[#delayed + 1] = { ms = ms, fn = fn } end
    package.loaded["ipc"] = setmetatable({ connected = true },
        { __index = function() return function() end end })
    dofile(here .. "/../mod/DRGTranslate/Scripts/main.lua")
    mock.keybinds["F9"]()
    mock.tick()
end

print("-- 同僚がいるホスト --")
local template, live = chat_widget(false), chat_widget(true)
press_f9(true, 4, { template, live })
check(#live.lines == 1 and live.lines[1].text == "[DRGTranslate] Translation OFF",
      "自分のチャット欄にお知らせが出る", #live.lines)
check(#template.lines == 0, "画面に出ていない設計図には書かない", #template.lines)
check(live.lines[1] and live.lines[1].fade_at_add < 0, "書く間は、すぐ消えないようにする")
check(live.FadeTime == 0.75, "チャット欄の設定は元に戻す", live.FadeTime)
check(#mock.displayed == 0, "全員に届く PostGameMessage は使わない", #mock.displayed)
for _, d in ipairs(delayed) do d.fn() end
mock.tick()
check(live.lines[1] and live.lines[1].FadeOut == 0.5, "しばらくしたら消える")

print("-- クライアント --")
live = chat_widget(true)
press_f9(false, 4, { live })
check(#mock.displayed == 1 and mock.displayed[1].via == "gamestate", "今までどおり PostGameMessage で出す")
check(#live.lines == 0, "チャット欄には直接書かない", #live.lines)

print("-- チャット欄が見つからない --")
local ok, err = pcall(press_f9, true, 4, {})
check(ok and #mock.displayed == 0, "落ちず、全員にも送らない", err)

if failures > 0 then
    print(failures .. " 件失敗")
    os.exit(1)
end
print("すべて通りました")
