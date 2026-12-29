-- util.lua の U.loop の単体テスト。UE4SS の版ごとに、使う関数を選び分けることを確かめる。
--
--   lua5.4 tools/util_test.lua

local here = (arg[0]:match("^(.*)[/\\]") or ".")
package.path = here .. "/../mod/DRGTranslate/Scripts/?.lua;" .. package.path

local U = require("util")

local logs = {}
U.log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end

local failures = 0
local function check(cond, label, detail)
    if cond then
        print("  ok   " .. label)
    else
        failures = failures + 1
        print("  FAIL " .. label .. (detail and ("  -> " .. tostring(detail)) or ""))
    end
end

--- その版の UE4SS にある関数だけを用意して U.loop を呼び、何がどう呼ばれたかを返す。
local function run(api, fn)
    local calls = {}
    local function recorder(name, fails)
        return function(ms, callback)
            if fails then error("no game thread hook available") end
            calls[#calls + 1] = { name = name, ms = ms, callback = callback }
        end
    end
    LoopInGameThreadWithDelay = api.game and recorder("game", api.game == "fails") or nil
    LoopAsync = api.async and recorder("async") or nil
    logs = {}
    local ok = U.loop(100, fn or function() end)
    return calls, ok
end

print("== util test ==")

local calls, ok = run({ game = true, async = true })
check(ok and #calls == 1 and calls[1].name == "game" and calls[1].ms == 100,
      "v4 ではゲームスレッドのループだけを使う（LoopAsync は非推奨）")

calls, ok = run({ async = true })
check(ok and #calls == 1 and calls[1].name == "async" and calls[1].ms == 100,
      "v3 では LoopAsync を使う")

calls, ok = run({ game = "fails", async = true })
check(ok and #calls == 1 and calls[1].name == "async" and #logs == 1
      and logs[1]:find("no game thread hook available", 1, true),
      "ゲームスレッドのループが使えなければ、理由をログに出して LoopAsync を使う", logs[1])

calls, ok = run({})
check(ok == false and #calls == 0 and #logs == 1 and logs[1]:find("^!!"),
      "どちらも無ければ、動かないことをログに出す", logs[1])

-- UE4SS は、コールバックが true を返すとループを止める
local count = 0
calls = run({ game = true }, function()
    count = count + 1
    if count == 1 then error("boom") end
    return true
end)
local first, second = calls[1].callback(), calls[1].callback()
check(first == false and second == false and count == 2 and #logs == 1 and logs[1]:find("boom", 1, true),
      "途中でエラーになっても、fn が true を返しても、ループは続く", logs[1])

print()
if failures == 0 then
    print("ALL PASS")
    os.exit(0)
end
print(failures .. " 件 FAIL")
os.exit(1)
