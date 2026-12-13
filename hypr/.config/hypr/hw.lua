-- Hardware dieses Rechners aus `hwprofil speichern` (~/.local/state/hwprofil/profil.lua).
-- Fehlt das Profil (allererster Start), wird es einmal erzeugt. Bei jedem Hyprland-Start schreibt autostart.lua es
-- neu (Platte in einen anderen Rechner umgezogen → ab dem nächsten Start stimmt es). Korrekturen von Hand:
-- ~/.config/hwprofil/merkmale.
--
--   local hw = require("hw")
--   hw.gpu                "intel" | "amd" | "nvidia" | ""   Haupt-GPU (die das Bild ausgibt)
--   hw.bildschirm_intern  z. B. "eDP-1"; "" bei einem Desktop
--   hw.has("akku")        Merkmal vorhanden? (siehe hwprofil --help)
local home = os.getenv("HOME") or ""
local state = (os.getenv("XDG_STATE_HOME") or (home .. "/.local/state")) .. "/hwprofil/profil.lua"

-- ohne Profil wie bisher (ThinkPad: eingebauter Bildschirm eDP-1), aber ohne GPU-Annahmen
local FALLBACK = { merkmale = {}, gpu = "", gpus = {}, bildschirm_intern = "eDP-1", helligkeit = "" }

local function load()
    local ok, p = pcall(dofile, state)
    if ok and type(p) == "table" then return p end
    os.execute("'" .. home .. "/.local/bin/hwprofil' speichern >/dev/null 2>&1")
    ok, p = pcall(dofile, state)
    if ok and type(p) == "table" then return p end
    return FALLBACK
end

local p = load()
local hw = {
    gpu = type(p.gpu) == "string" and p.gpu or "",
    gpus = type(p.gpus) == "table" and p.gpus or {},
    bildschirm_intern = type(p.bildschirm_intern) == "string" and p.bildschirm_intern or "",
    helligkeit = type(p.helligkeit) == "string" and p.helligkeit or "",
}
local merkmale = type(p.merkmale) == "table" and p.merkmale or {}

function hw.has(m)
    return merkmale[m] == true
end

return hw
