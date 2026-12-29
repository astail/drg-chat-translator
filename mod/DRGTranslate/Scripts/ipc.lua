-- DRGTranslate : ローカル常駐プロセス(bridge)とのファイルIPC
--
-- UE4SS の Lua にはソケットが無いため、追記専用の2本のテキストファイルで
-- 双方向通信する。各ファイルの書き手は片側だけなので競合しない。
--
--   <dir>/to_bridge.txt   ゲーム -> bridge   (ゲームが追記 / bridge が読む)
--   <dir>/to_game.txt     bridge -> ゲーム   (bridge が追記 / ゲームが読む)
--   <dir>/bridge.alive    bridge の生存確認用
--
-- 行フォーマット: <TYPE>\t<field>\t<field>... \n （フィールドは util.esc 済み）

local U = require("util")

local M = {}

M.dir = nil
M.connected = false

local path_to_bridge, path_to_game, path_alive, path_game_alive
local read_offset = 0
local next_id = 1
local pending = {}
local handlers = {}
local outbox = {}
local alive_miss = 0
local now_ms = 0
local bridge_boot = nil
local on_connect = nil

-- 返事を待つ上限。bridge の翻訳は LLM で既定20秒・再試行1回かかりうるので、余裕を見る
local PENDING_TTL_MS = 60000
-- 書き出せずに溜まる送信キューの上限。超えたら古いものから捨てる
local MAX_OUTBOX = 200

local SEP = package.config:sub(1, 1)

local function join(dir, name)
    return dir .. SEP .. name
end

-- 通信用のファイルは開いたままにして読み書きする。Windows では、開くたびにウイルス対策の
-- 検査を待つことがある（Defender では、bridge が書き換えたファイルなら1回 約5ms、ゲームの
-- 起動中は2秒ほど）。UE4SS v4 ではゲームスレッドで開くので、待った分だけゲームが止まる
local files = {}

local function open_kept(path, mode)
    if not files[path] then
        local f = io.open(path, mode)
        -- バッファを使うと、読み直しても前に読んだ中身が返ることがある。書くほうも、すぐ相手に見えるように
        if f then f:setvbuf("no") end
        files[path] = f
    end
    return files[path]
end

--- 閉じる。読み書きに失敗したときに呼び、次に使うときに開き直させる。
local function close_kept(path)
    if files[path] then files[path]:close() end
    files[path] = nil
end

local function truncate(path)
    local f = io.open(path, "wb")
    if f then f:close() end
end

--- 通信フォルダを決定して初期化する
function M.init(dir_override)
    local dir = dir_override
    if not dir or dir == "" then
        local appdata = os.getenv("APPDATA")
        if not appdata or appdata == "" then
            appdata = os.getenv("TEMP") or "."
        end
        dir = appdata .. SEP .. "DRGTranslate"
    end
    M.dir = dir

    local probe = io.open(join(dir, ".probe"), "wb")
    if probe then
        probe:close()
        os.remove(join(dir, ".probe"))
    elseif SEP == "\\" then
        os.execute(string.format('mkdir "%s" 2>nul', dir))
    else
        os.execute(string.format('mkdir -p "%s" 2>/dev/null', dir))
    end

    for path in pairs(files) do close_kept(path) end
    path_to_bridge = join(dir, "to_bridge.txt")
    path_to_game   = join(dir, "to_game.txt")
    path_alive     = join(dir, "bridge.alive")
    path_game_alive = join(dir, "game.alive")

    truncate(path_to_bridge)
    truncate(path_to_game)
    -- MOD の読み込みはゲームスレッドの外で行われるので、ここで開いておく
    open_kept(path_to_bridge, "ab")
    open_kept(path_to_game, "rb")
    open_kept(path_alive, "rb")
    open_kept(path_game_alive, "wb")
    read_offset = 0
    pending = {}
    outbox = {}
    M.connected = false
    bridge_boot = nil

    U.log("IPC dir: %s", dir)
    return true
end

--- 生の行を送信キューに積む。
function M.send(...)
    if not path_to_bridge then return false end
    local parts = { ... }
    for i = 1, #parts do parts[i] = U.esc(parts[i]) end
    local line = table.concat(parts, "\t") .. "\n"
    outbox[#outbox + 1] = line
    if #outbox > MAX_OUTBOX then
        table.remove(outbox, 1)
        U.log_once("outbox_full", "Too many lines waiting to be written to the bridge; "
            .. "dropping the oldest (is %s writable?)", tostring(path_to_bridge))
    end
    return true
end

--- 溜まった送信キューを書き出す。ポーリングループからのみ呼ぶこと。
function M.flush()
    if #outbox == 0 or not path_to_bridge then return end
    -- 先に取り出してから書く。書いている間にゲームスレッドが積んだ行を、
    -- 最後に outbox を空にするときに捨ててしまわないため
    local batch = outbox
    outbox = {}
    local f = open_kept(path_to_bridge, "ab")
    if not (f and f:write(table.concat(batch))) then
        close_kept(path_to_bridge)
        for _, line in ipairs(outbox) do batch[#batch + 1] = line end
        outbox = batch
        U.log_once("flush_failed", "Could not write to %s; retrying every tick",
            tostring(path_to_bridge))
        return
    end
    U.dbg("-> %d line(s)", #batch)
end

--- 翻訳リクエスト
function M.request(kind, sender, text, on_result, on_error, host)
    local id = next_id
    next_id = next_id + 1
    pending[id] = { on_result = on_result, on_error = on_error, kind = kind, text = text,
                    at = now_ms }
    M.send("REQ", tostring(id), kind, sender or "", text or "", host and "1" or "0")
    return id
end

function M.on(msg_type, fn)
    handlers[msg_type] = fn
end

local function dispatch(fields)
    local t = fields[1]
    if t == "RES" then
        local id = tonumber(fields[2] or "")
        local p = id and pending[id]
        if p then
            pending[id] = nil
            if p.on_result then
                local extra = {}
                for i = 6, #fields do
                    if fields[i] ~= "" then extra[#extra + 1] = fields[i] end
                end
                p.on_result(fields[4] or "", fields[5] or "", extra, p)
            end
        end
        return
    end

    if t == "ERR" then
        local id = tonumber(fields[2] or "")
        local p = id and pending[id]
        if p then
            pending[id] = nil
            if p.on_error then p.on_error(fields[3] or "") end
        end
        U.dbg("bridge error: %s", fields[3] or "")
        return
    end

    local h = handlers[t]
    if h then h(fields) end
end

--- to_game.txt の未読分を読んで処理する。ポーリングループからのみ呼ぶこと
--- （UE4SS v4 ではゲームスレッド、v3 ではゲームスレッドの外で動く）。
function M.poll()
    if not path_to_game then return end

    local f = open_kept(path_to_game, "rb")
    local size = f and f:seek("end")
    if size == nil then
        close_kept(path_to_game)
        return
    end
    if size < read_offset then
        read_offset = 0
    end
    if size == read_offset then return end

    f:seek("set", read_offset)
    local chunk = f:read("a") or ""

    local last_nl = chunk:match("^.*()\n")
    if not last_nl then return end
    local complete = chunk:sub(1, last_nl)
    read_offset = read_offset + #complete

    for line in complete:gmatch("([^\n]*)\n") do
        if line ~= "" then
            local raw = U.split_tab(line)
            local fields = {}
            for i, v in ipairs(raw) do fields[i] = U.unesc(v) end
            local ok, err = pcall(dispatch, fields)
            if not ok then U.log("dispatch error: %s", tostring(err)) end
        end
    end
end

--- こちらの生存を bridge に知らせる。bridge.alive と対称。
function M.beat(version)
    if not path_game_alive then return end
    local f = open_kept(path_game_alive, "wb")
    -- 毎回同じ長さなので、先頭から上書きすれば前の中身は残らない
    if not (f and f:seek("set", 0)
            and f:write(string.format("%s %d\n", tostring(version or "?"), os.time()))) then
        close_kept(path_game_alive)
    end
end

--- bridge とつながったとき（つながり直したとき・bridge が入れ替わったときも）に呼ぶ関数。
--- bridge は起動時に to_bridge.txt を空にするので、それより前に送った HELLO / NAME は
--- 届いていない。ここで送り直す。
function M.set_on_connect(fn)
    on_connect = fn
end

--- bridge.alive の中身を読む。「<版> <起動番号> <UNIX時刻>」（起動番号の無い古い形も読む）。
--- 行全体で合わせること。行末だけで合わせると、古い形の版の数字（0.7.0 の 0）を起動番号と読む
local function read_alive(content)
    local boot, ts = content:match("^%S+%s+(%d+)%s+(%d+)%s*$")
    if ts then return tonumber(ts), boot end
    return tonumber(content:match("(%d+)%s*$") or ""), nil
end

--- bridge が動いているか。
function M.check_alive()
    local fresh = false
    local boot, content = nil, nil
    local f = path_alive and open_kept(path_alive, "rb")
    if f then
        f:seek("set", 0)
        content = f:read("a")
        local ts
        ts, boot = read_alive(content or "")
        if ts then
            local age = os.time() - ts
            fresh = (age >= -5 and age <= 10)
        end
    end

    if fresh then
        alive_miss = 0
        -- 切断に気づく前（約4秒以内）に bridge が再起動しても、起動番号が変わるので分かる
        local restarted = M.connected and boot ~= nil and bridge_boot ~= nil and boot ~= bridge_boot
        bridge_boot = boot
        if not M.connected or restarted then
            M.connected = true
            U.log(restarted and "The bridge restarted" or "Connected to the bridge")
            if on_connect then
                local ok, err = pcall(on_connect)
                if not ok then U.log("on_connect error: %s", tostring(err)) end
            end
        end
        return true
    end

    -- 開いたままだと、bridge が終わるときに bridge.alive を消せない。空のときは閉じない。
    -- bridge が書き直している途中に読んだだけで、閉じると次の回に開くのを待つことになる
    if content ~= "" then close_kept(path_alive) end
    alive_miss = alive_miss + 1
    if M.connected and alive_miss > 3 then
        M.connected = false
        U.log("Lost the bridge (is run_bridge.bat still running?)")
    end
    return false
end

--- 時刻を進め、返事の来ない要求を捨てる。ポーリングループから定期的に呼ぶ。
--- bridge が落ちたり再起動で to_bridge.txt が空になったりすると、返事は二度と来ない。
function M.expire_pending(now)
    now_ms = now
    local expired = 0
    for id, p in pairs(pending) do
        if now_ms - p.at > PENDING_TTL_MS then
            pending[id] = nil
            expired = expired + 1
            if p.on_error then pcall(p.on_error, "timeout") end
        end
    end
    if expired > 0 then
        U.log_once("pending_timeout", "No reply from the bridge for a translation request; "
            .. "gave up on it (is DRGTranslate.exe still running?)")
        U.dbg("gave up on %d request(s) with no reply", expired)
    end
    return expired
end

function M.pending_count()
    local n = 0
    for _ in pairs(pending) do n = n + 1 end
    return n
end

return M
