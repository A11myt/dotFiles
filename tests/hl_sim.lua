-- Prüfstand für die Hyprland-Lua-Config ohne Hyprland: eine Attrappe der globalen hl-API.
--
--   lua5.1 tests/hl_sim.lua <config-ordner> <einstieg.lua> [monitore]
--   lua5.1 tests/hl_sim.lua --dispatch '<lua-ausdruck>'      (z. B. hyprctl dispatch 'hl.dsp.exit()')
--   lua5.1 tests/hl_sim.lua --list-dsp                        (bekannte hl.dsp-Aktionen, eine je Zeile)
--
-- Führt die Config aus, löst danach alle registrierten Ereignisse (hyprland.start, monitor.added …)
-- und Gesten mit Lua-Funktion aus und gibt pro Zeile einen Eintrag als JSON aus:
--   {"t":"bind","keys":"SUPER + C","action":{...},"opts":{...},"src":"keybinds.lua:7"}
--   {"t":"exec","cmd":"…","src":"…"}  (hl.exec_cmd und hl.dsp.exec_cmd)
--   {"t":"monitor","output":"…","mode":"…",…,"src":"…"}  (hl.monitor)
--   {"t":"error","msg":"…"}           (Fehler beim Laden, in einem Ereignis oder falsche Argumente)
-- Unbekannte hl-Funktionen (Tippfehler wie hl.windowrule) sind Fehler. Die Liste unten ist der
-- Teil der API, den diese Config nutzt – neue Funktionen hier eintragen.
-- monitore: Anzahl externer Monitore für hl.get_monitors() (Standard 2).

local unpack = unpack or table.unpack       -- luacheck: ignore 143
local loadstring = loadstring or load      -- luacheck: ignore 143
local out = {}

-- ── Mini-JSON ──
local function json(v)
    local t = type(v)
    if t == "table" then
        if next(v) == nil then return "{}" end
        if #v > 0 then
            local parts = {}
            for _, x in ipairs(v) do parts[#parts + 1] = json(x) end
            return "[" .. table.concat(parts, ",") .. "]"
        end
        local keys = {}
        for k in pairs(v) do keys[#keys + 1] = tostring(k) end
        table.sort(keys)
        local parts = {}
        for _, k in ipairs(keys) do
            local x = v[k]
            if x == nil then x = v[tonumber(k)] end
            parts[#parts + 1] = json(k) .. ":" .. json(x)
        end
        return "{" .. table.concat(parts, ",") .. "}"
    elseif t == "string" then
        return '"' .. v:gsub('[%c"\\]', function(c)
            local map = { ['"'] = '\\"', ["\\"] = "\\\\", ["\n"] = "\\n", ["\t"] = "\\t" }
            return map[c] or string.format("\\u%04x", c:byte())
        end) .. '"'
    elseif t == "number" or t == "boolean" then
        return tostring(v)
    elseif t == "function" then
        return '"<function>"'
    end
    return "null"
end

local function emit(e) out[#out + 1] = json(e) end

-- Aufrufstelle in der Config (Datei:Zeile), für verständliche Meldungen
local function where()
    for level = 3, 8 do
        local info = debug.getinfo(level, "Sl")
        if not info then break end
        if info.short_src and not info.short_src:find("hl_sim.lua", 1, true) and info.currentline > 0 then
            return (info.short_src:gsub("^.*/", "")) .. ":" .. info.currentline
        end
    end
    return "?"
end

local function fail(msg) error(msg .. " (" .. where() .. ")", 0) end

local function want(v, types, what)
    for t in types:gmatch("[^|]+") do
        if type(v) == t then return end
    end
    fail(what .. ": erwartet " .. types .. ", bekommen " .. type(v))
end

-- ── Aktionen (hl.dsp.*): Tabellen, die bind/dispatch annehmen ──
local ACTION = {}
local function action(name, check)
    return function(...)
        local args = { ... }
        if check then check(unpack(args)) end
        return setmetatable({ dsp = name, args = args }, ACTION)
    end
end
local function opt_table(name) return function(a) if a ~= nil then want(a, "table", name) end end end
local function req_table(name) return function(a) want(a, "table", name) end end

local function strict(tbl, prefix)
    return setmetatable(tbl, { __index = function(_, k)
        fail("unbekannte Funktion " .. prefix .. "." .. tostring(k))
    end })
end

local dsp = strict({
    exec_cmd = function(cmd)
        want(cmd, "string", "hl.dsp.exec_cmd")
        return setmetatable({ dsp = "exec_cmd", args = { cmd }, src = where() }, ACTION)
    end,
    exit   = action("exit"),
    focus  = action("focus", req_table("hl.dsp.focus")),
    layout = action("layout", function(a) want(a, "string", "hl.dsp.layout") end),
    dpms   = action("dpms", opt_table("hl.dsp.dpms")),
    window = strict({
        close      = action("window.close", opt_table("hl.dsp.window.close")),
        float      = action("window.float", opt_table("hl.dsp.window.float")),
        pseudo     = action("window.pseudo", opt_table("hl.dsp.window.pseudo")),
        fullscreen = action("window.fullscreen", opt_table("hl.dsp.window.fullscreen")),
        move       = action("window.move", req_table("hl.dsp.window.move")),
        resize     = action("window.resize", opt_table("hl.dsp.window.resize")),
        drag       = action("window.drag"),
    }, "hl.dsp.window"),
    workspace = strict({
        move           = action("workspace.move", req_table("hl.dsp.workspace.move")),
        toggle_special = action("workspace.toggle_special",
                                function(a) want(a, "string", "hl.dsp.workspace.toggle_special") end),
    }, "hl.dsp.workspace"),
}, "hl.dsp")

local function is_action(a) return getmetatable(a) == ACTION end

-- ── Zustand für die Abfragen ──
local n_ext = tonumber(arg[3] or "2") or 2
local monitors = { { name = "eDP-1", x = 0, id = 0 } }
for i = 1, n_ext do monitors[#monitors + 1] = { name = "DP-" .. (i + 2), x = 1920 * i, id = i } end
local workspaces = { { id = 1 }, { id = 2 } }
local handlers, gestures = {}, {}

-- Bekannte Abschnitte von hl.config (oberste Ebene bzw. Teil vor dem ersten Punkt)
local CONFIG_SECTIONS = {}
for s in ([[general decoration animations input gestures group misc binds xwayland opengl render cursor
            ecosystem debug dwindle master experimental quirks plugin]]):gmatch("%S+") do
    CONFIG_SECTIONS[s] = true
end

-- Schlüssel von hl.monitor (Teil, den diese Config und `bildschirm` nutzen)
local MONITOR_KEYS = {}
for k in ("output mode position scale transform mirror disabled bitdepth vrr"):gmatch("%S+") do
    MONITOR_KEYS[k] = true
end

local EVENTS = {}
for e in ([[hyprland.start hyprland.shutdown config.reloaded monitor.added monitor.removed
            workspace.active window.open window.close window.active]]):gmatch("%S+") do
    EVENTS[e] = true
end

hl = strict({   -- luacheck: ignore 111
    dsp = dsp,
    bind = function(keys, act, opts)
        want(keys, "string", "hl.bind: Tasten")
        if not is_action(act) and type(act) ~= "function" then
            fail("hl.bind(" .. keys .. "): zweites Argument ist keine hl.dsp-Aktion")
        end
        if opts ~= nil then want(opts, "table", "hl.bind: Optionen") end
        local a = is_action(act) and { dsp = act.dsp, args = act.args } or { dsp = "<function>" }
        emit({ t = "bind", keys = keys, action = a, opts = opts or {}, src = where() })
        if is_action(act) and act.dsp == "exec_cmd" then
            emit({ t = "exec", cmd = act.args[1], src = act.src })
        end
    end,
    exec_cmd = function(cmd)
        want(cmd, "string", "hl.exec_cmd")
        emit({ t = "exec", cmd = cmd, src = where() })
    end,
    dispatch = function(act)
        if not is_action(act) then fail("hl.dispatch: keine hl.dsp-Aktion") end
        if act.dsp == "exec_cmd" then emit({ t = "exec", cmd = act.args[1], src = act.src }) end
    end,
    env = function(k, v)
        want(k, "string", "hl.env: Name"); want(v, "string", "hl.env(" .. tostring(k) .. ")")
        emit({ t = "env", name = k, value = v })
    end,
    config = function(c)
        want(c, "table", "hl.config")
        for k in pairs(c) do
            local section = tostring(k):match("^[^.]+")
            if not CONFIG_SECTIONS[section] then fail("hl.config: unbekannter Abschnitt '" .. tostring(k) .. "'") end
        end
    end,
    monitor = function(m)
        want(m, "table", "hl.monitor"); want(m.output, "string", "hl.monitor: output")
        for k in pairs(m) do
            if not MONITOR_KEYS[k] then fail("hl.monitor: unbekannter Schlüssel '" .. tostring(k) .. "'") end
        end
        local e = { t = "monitor", src = where() }
        for k, v in pairs(m) do e[k] = v end
        emit(e)
    end,
    device = function(d) want(d, "table", "hl.device"); want(d.name, "string", "hl.device: name") end,
    curve = function(name, c) want(name, "string", "hl.curve: Name"); want(c, "table", "hl.curve") end,
    animation = function(a) want(a, "table", "hl.animation"); want(a.leaf, "string", "hl.animation: leaf") end,
    window_rule = function(r) want(r, "table", "hl.window_rule"); want(r.match, "table", "hl.window_rule: match") end,
    layer_rule = function(r) want(r, "table", "hl.layer_rule"); want(r.match, "table", "hl.layer_rule: match") end,
    workspace_rule = function(r)
        want(r, "table", "hl.workspace_rule"); want(r.workspace, "string", "hl.workspace_rule: workspace")
    end,
    gesture = function(g)
        want(g, "table", "hl.gesture"); want(g.fingers, "number", "hl.gesture: fingers")
        want(g.action, "string|function", "hl.gesture: action")
        if type(g.action) == "function" then gestures[#gestures + 1] = { g.action, where() } end
    end,
    on = function(event, fn)
        want(event, "string", "hl.on: Ereignis"); want(fn, "function", "hl.on(" .. event .. ")")
        if not EVENTS[event] then fail("hl.on: unbekanntes Ereignis '" .. event .. "'") end
        handlers[#handlers + 1] = { event, fn, where() }
    end,
    get_monitors = function() return monitors end,
    get_workspaces = function() return workspaces end,
    get_active_workspace = function() return workspaces[1] end,
}, "hl")

-- Fehler mit Ort ausgeben
local function try(fn, ctx)
    local ok, err = xpcall(fn, function(e) return tostring(e) end)
    if not ok then emit({ t = "error", msg = (ctx and (ctx .. ": ") or "") .. err }) end
    return ok
end

if arg[1] == "--list-dsp" then
    -- alle bekannten Aktionen, z. B. "window.move" (für den Abgleich mit Skripten/QML)
    local function walk(t, prefix)
        for k, v in pairs(t) do
            if type(v) == "table" then walk(v, prefix .. k .. ".") else emit(prefix .. k) end
        end
    end
    walk(dsp, "")
elseif arg[1] == "--dispatch" then
    -- Ausdruck aus `hyprctl dispatch '…'` / `hyprctl eval "…"` prüfen
    local chunk, err = loadstring("return " .. arg[2])
    if not chunk then chunk, err = loadstring(arg[2]) end
    if not chunk then
        emit({ t = "error", msg = "Syntax: " .. err })
    else
        try(function()
            local r = chunk()
            if r ~= nil and not is_action(r) then error("Ergebnis ist keine hl.dsp-Aktion", 0) end
        end)
    end
else
    local dir, entry = arg[1], arg[2]
    package.path = dir .. "/?.lua;" .. dir .. "/?/init.lua"
    package.cpath = ""
    if try(function() dofile(dir .. "/" .. entry) end, "Laden") then
        for _, h in ipairs(handlers) do try(h[2], "Ereignis " .. h[1] .. " (" .. h[3] .. ")") end
        for _, g in ipairs(gestures) do try(g[1], "Geste (" .. g[2] .. ")") end
    end
end

io.write(table.concat(out, "\n"), #out > 0 and "\n" or "")
