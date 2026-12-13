hl.env("XCURSOR_SIZE",        "24")
hl.env("HYPRCURSOR_SIZE",     "24")
hl.env("GDK_SCALE",           "1")
hl.env("QT_SCALE_FACTOR",     "1")
hl.env("QT_QPA_PLATFORMTHEME", "qt5ct")  -- Qt5 → qt5ct, Qt6 → qt6ct (das Plugin hört auch auf "qt5ct"); Matugen-Palette
hl.env("XDG_CURRENT_DESKTOP", "Hyprland")
-- eigene Tools (wallthemes, dotdoctor) für Keybinds; nur einmal voranstellen (reload läuft oft)
do
    local bin, path = os.getenv("HOME") .. "/.local/bin", os.getenv("PATH") or "/usr/bin"
    if not (":" .. path .. ":"):find(":" .. bin .. ":", 1, true) then
        hl.env("PATH", bin .. ":" .. path)
    end
end
hl.env("SSH_AUTH_SOCK",       (os.getenv("XDG_RUNTIME_DIR") or "/run/user/1000") .. "/ssh-agent.socket")

-- Grafik je nach Haupt-GPU (hwprofil, siehe hw.lua): VA-API-Treiber für Video-Beschleunigung
-- (mpv, Firefox, wf-recorder) und Eigenheiten der Treiber. Pakete dazu: packages/hw/gpu-*.txt
local hw = require("hw")
if hw.gpu == "intel" then
    hl.env("LIBVA_DRIVER_NAME",       "iHD")       -- intel-media-driver (Broadwell und neuer)
    hl.env("WLR_NO_HARDWARE_CURSORS", "1")         -- Intel HD 520 (T470): Cursor flackerte
elseif hw.gpu == "amd" then
    hl.env("LIBVA_DRIVER_NAME",       "radeonsi")  -- steckt in mesa
elseif hw.gpu == "nvidia" then                     -- wiki.hypr.land/Nvidia
    hl.env("LIBVA_DRIVER_NAME",         "nvidia")  -- libva-nvidia-driver
    hl.env("__GLX_VENDOR_LIBRARY_NAME", "nvidia")
    hl.env("NVD_BACKEND",               "direct")
end
