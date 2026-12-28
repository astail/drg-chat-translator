-- ipc.lua の接続判定とファイルの読み書きの単体テスト。bridge を起動せずに走る。
--
--   lua5.4 tools/ipc_test.lua
--
-- bridge.alive を手で書き換えて、つながったとき・つながり直したとき・bridge が
-- 入れ替わったとき（起動番号が変わったとき）に HELLO を送り直す合図が出ることを確かめる。
-- MOD は通信用のファイルを開いたままにして使うので、bridge が起動や終了のときに空にしたり
-- 消したりしても、読み書きが続くことも確かめる。

local here = (arg[0]:match("^(.*)[/\\]") or ".")
package.path = here .. "/../mod/DRGTranslate/Scripts/?.lua;" .. package.path

local U = require("util")
U.log = function() end  -- テストの出力を汚さない

local IPC = require("ipc")

local dir = os.tmpname()
os.remove(dir)
os.execute(string.format('mkdir -p "%s"', dir))
IPC.init(dir)

local connects = 0
IPC.set_on_connect(function() connects = connects + 1 end)

local failures = 0
local function check(cond, label, detail)
    if cond then
        print("  ok   " .. label)
    else
        failures = failures + 1
        print("  FAIL " .. label .. (detail and ("  -> " .. tostring(detail)) or ""))
    end
end

-- io.open を差し替えるテストがあるので、テストの側はいつも本物を使う
local open = io.open

local function write_file(name, content, mode)
    local f = assert(open(dir .. "/" .. name, mode or "wb"))
    f:write(content)
    f:close()
end

local function read_file(name)
    local f = assert(open(dir .. "/" .. name, "rb"))
    local content = f:read("a")
    f:close()
    return content
end

local function write_alive(content)
    write_file("bridge.alive", content)
end

--- bridge が普通に終わったとき（drg_bridge.py の cleanup）。時刻に 0 を書いてから消す
local function lose()
    write_alive("0.7.1 1000 0\n")
    os.remove(dir .. "/bridge.alive")
    for _ = 1, 5 do IPC.check_alive() end
end

print("== ipc test ==")

IPC.check_alive()
check(not IPC.connected and connects == 0, "bridge.alive が無ければつながらない")

write_alive(string.format("0.7.1 1000 %d\n", os.time()))
IPC.check_alive()
check(IPC.connected and connects == 1, "つながったら合図が出る", connects)

IPC.check_alive()
IPC.check_alive()
check(connects == 1, "同じ bridge のままなら合図は1回だけ", connects)

write_alive(string.format("0.7.1 2000 %d\n", os.time()))
IPC.check_alive()
check(IPC.connected and connects == 2,
      "切断に気づく前に bridge が入れ替わっても（起動番号が変わる）合図が出る", connects)

lose()
check(not IPC.connected, "bridge.alive が消えて4回続けば切断とみなす")
write_alive(string.format("0.7.1 2000 %d\n", os.time()))
IPC.check_alive()
check(IPC.connected and connects == 3, "つながり直したら合図が出る", connects)

-- 起動番号を書かない古い bridge（「<版> <時刻>」）
lose()
write_alive(string.format("0.7.0 %d\n", os.time()))
IPC.check_alive()
check(IPC.connected and connects == 4, "古い形の bridge.alive でもつながる", connects)
-- 版の末尾の数字（0.7.0 の 0 と 0.6.9 の 9）を起動番号と読むと、入れ替わったと誤判定する
write_alive(string.format("0.6.9 %d\n", os.time()))
IPC.check_alive()
check(connects == 4, "古い形では版の数字を起動番号と取り違えない", connects)

write_alive(string.format("0.7.1 3000 %d\n", os.time() - 60))
for _ = 1, 5 do IPC.check_alive() end
check(not IPC.connected, "時刻が古い bridge.alive は生きているとみなさない")

-- MOD が開いたままにしていると、Windows では bridge が bridge.alive を消せずに残る
write_alive(string.format("0.7.1 4000 %d\n", os.time()))
IPC.check_alive()
write_alive("0.7.1 4000 0\n")
for _ = 1, 3 do IPC.check_alive() end
local still = IPC.connected
IPC.check_alive()
check(still and not IPC.connected, "bridge.alive が消えずに残っても、時刻が 0 なら4回で切断とみなす")

--- 本物のファイルの、methods にあるものだけを差し替える
local function wrap(f, methods)
    return setmetatable(methods, { __index = function(_, name)
        return function(_, ...) return f[name](f, ...) end
    end })
end

-- Windows では、開くたびにウイルス対策の検査を待つことがある。UE4SS v4 ではゲームスレッドで
-- 読み書きするので、つながっている間（最初の回も、毎秒・毎回も）は開かずに済ませること
do
    write_alive(string.format("0.7.1 5000 %d\n", os.time()))
    IPC.init(dir)
    local opened = {}
    io.open = function(path, mode)
        opened[#opened + 1] = path
        return open(path, mode)
    end
    for i = 1, 3 do
        write_alive(string.format("0.7.1 5000 %d\n", os.time()))
        write_file("to_game.txt", "NOTE\t" .. i .. "\n", "ab")
        IPC.send("NAME", tostring(i))
        IPC.poll()
        IPC.flush()
        IPC.check_alive()
        IPC.beat("0.7.1")
    end
    check(IPC.connected and #opened == 0, "つながっている間は、ループの中でファイルを開かない",
          table.concat(opened, ", "))

    write_alive("")
    IPC.check_alive()
    write_alive(string.format("0.7.1 5000 %d\n", os.time()))
    IPC.check_alive()
    io.open = open
    check(IPC.connected and #opened == 0, "bridge が書き直す途中の空の bridge.alive を読んでも、開き直さない",
          table.concat(opened, ", "))
end

-- つながっていない間は、bridge が消せるように毎回閉じる。閉じ忘れて溜めないこと
do
    local count = 0
    io.open = function(path, mode)
        local f = open(path, mode)
        if not f then return f end
        count = count + 1
        return wrap(f, { close = function() count = count - 1; return f:close() end })
    end
    write_alive("0.7.1 5000 0\n")
    IPC.init(dir)
    IPC.check_alive()
    local before = count
    for _ = 1, 10 do IPC.check_alive() end
    io.open = open
    check(count == before, "つながっていない間に、開いたままのファイルが増えない", count - before)
end

-- bridge が書いている途中に読んでも、行がそろうまで待ってから、1回だけ処理すること
do
    IPC.init(dir)
    local got = {}
    IPC.on("SAY", function(fields) got[#got + 1] = fields[2] end)
    for _, part in ipairs({ "SAY\tfir", "st\nSAY\tsec", "ond\n" }) do
        write_file("to_game.txt", part, "ab")
        IPC.poll()
    end
    check(table.concat(got, ",") == "first,second", "途中まで届いた行は、そろってから1回だけ処理する",
          table.concat(got, ","))
end

-- 開いたままのファイルが読めなくなったとき（ドライブが一度外れたなど）は、次の回に開き直すこと
do
    io.open = function(path, mode)
        local f = open(path, mode)
        if not f or not path:match("to_game") then return f end
        return wrap(f, { seek = function() return nil, "device not ready" end })
    end
    IPC.init(dir)
    io.open = open
    local got = nil
    IPC.on("SAY", function(fields) got = fields[2] end)
    write_file("to_game.txt", "SAY\thello\n", "ab")
    IPC.poll()
    IPC.poll()
    check(got == "hello", "to_game.txt を読めなくなったら、次の回に開き直して読む", got)
end

-- bridge は起動時に3つのファイルを空にする。開いたままでも、空になったあとの分を読み書きできること
do
    IPC.init(dir)
    local got = {}
    IPC.on("SAY", function(fields) got[#got + 1] = fields[2] end)
    write_file("to_game.txt", "SAY\tbefore the restart\n", "ab")
    IPC.poll()
    IPC.send("NAME", "before")
    IPC.flush()
    IPC.beat("0.7.1")

    for _, name in ipairs({ "to_game.txt", "to_bridge.txt", "game.alive" }) do write_file(name, "") end

    write_file("to_game.txt", "SAY\tafter\n", "ab")
    IPC.poll()
    check(table.concat(got, ",") == "before the restart,after", "空になった to_game.txt の続きを読む",
          table.concat(got, ","))
    IPC.send("NAME", "after")
    IPC.flush()
    check(read_file("to_bridge.txt") == "NAME\tafter\n", "空になった to_bridge.txt の先頭から書く",
          read_file("to_bridge.txt"))
    IPC.beat("0.7.1")
    check(read_file("game.alive"):match("^0%.7%.1 %d+\n$"), "空になった game.alive に時刻を書き直す",
          read_file("game.alive"))
end

--- MOD がファイルに書く瞬間に on_write を呼びながら body を走らせる。
--- on_write が false を返したら書き込みに失敗したことにし、そのファイルは開き直すまで使えなくする
local function with_writer(on_write, body)
    io.open = function(path, mode)
        local f = open(path, mode)
        if not f then return f end
        local broken = false
        return wrap(f, { write = function(_, text)
            broken = broken or on_write() == false
            if broken then return nil, "disk full" end
            return f:write(text)
        end })
    end
    IPC.init(dir)
    body()
    io.open = open
    IPC.init(dir)
end

-- 書き出している間にゲームスレッドが積んだ行を失わないこと（UE4SS v3 では別のスレッドで動く）
do
    local added, content = false, nil
    with_writer(function()
        if not added then
            added = true
            IPC.send("NAME", "second")
        end
    end, function()
        IPC.send("NAME", "first")
        IPC.flush()
        IPC.flush()
        content = read_file("to_bridge.txt")
    end)
    check(content == "NAME\tfirst\nNAME\tsecond\n", "書き出し中に積まれた行も次に書き出される", content)
end

-- 書き出せなかったときは、溜まっていた行を順番どおりに残し、次に開き直して続きに書くこと
do
    local writes, content = 0, nil
    with_writer(function()
        writes = writes + 1
        if writes == 2 then IPC.send("NAME", "kept2"); return false end
    end, function()
        IPC.send("NAME", "sent")
        IPC.flush()
        IPC.send("NAME", "kept1")
        IPC.flush()
        IPC.flush()
        content = read_file("to_bridge.txt")
    end)
    check(content == "NAME\tsent\nNAME\tkept1\nNAME\tkept2\n", "書き出せなかった行は順番どおりに残る", content)
end

do
    local writes, content = 0, nil
    with_writer(function()
        writes = writes + 1
        return writes > 1
    end, function()
        IPC.beat("0.7.1")
        IPC.beat("0.7.1")
        content = read_file("game.alive")
    end)
    check(content:match("^0%.7%.1 %d+\n$"), "生存通知が書けなかったら、次の回に開き直して書く", content)
end

-- 起動したときに開けなくても（ほかのプログラムがつかんでいるなど）、次の回から使えること
do
    io.open = function() return nil, "in use" end
    IPC.init(dir)
    IPC.send("NAME", "kept")
    for _, use in ipairs({ IPC.poll, IPC.flush, IPC.check_alive, IPC.beat }) do use() end
    io.open = open

    local got = nil
    IPC.on("SAY", function(fields) got = fields[2] end)
    for _, name in ipairs({ "to_game.txt", "to_bridge.txt", "game.alive" }) do write_file(name, "") end
    write_file("to_game.txt", "SAY\thello\n", "ab")
    write_alive(string.format("0.7.1 6000 %d\n", os.time()))
    IPC.poll()
    IPC.flush()
    IPC.check_alive()
    IPC.beat("0.7.1")
    check(got == "hello" and read_file("to_bridge.txt") == "NAME\tkept\n" and IPC.connected
          and read_file("game.alive") ~= "", "起動したときに開けなかったファイルも、次の回から使える")
end

os.remove(dir .. "/bridge.alive")
os.remove(dir .. "/to_bridge.txt")
os.remove(dir .. "/to_game.txt")
os.remove(dir .. "/game.alive")
os.remove(dir)

print()
if failures == 0 then
    print("ALL PASS")
    os.exit(0)
end
print(failures .. " 件 FAIL")
os.exit(1)
