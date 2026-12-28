-- Hyprland 0.57.2 Lua Configuration (Rainby Dark/Light)
-- Dynamic palette loaded from ~/.config/hypr/.theme.lua via colors.lua

local home = os.getenv("HOME") or ""

-- Clear module cache so `hyprctl reload` always picks up darkman theme swaps
package.loaded["colors"] = nil
local colors = require("colors")

------------------
---- MONITORS ----
------------------
-- See https://wiki.hypr.land/configuring/core/monitors/
hl.monitor({
    output   = "eDP-1",
    mode     = "3072x1920@120",
    position = "0x0",
    scale    = 1.5,
})

hl.monitor({
    output   = "HEADLESS-2",
    mode     = "1920x1080@60",
    position = "3072x0",
    scale    = 1.0,
})

-------------------------------
---- ENVIRONMENT VARIABLES ----
-------------------------------
-- See https://wiki.hypr.land/configuring/core/environment-variables/
hl.env("XCURSOR_THEME", "phinger-cursors-dark")
hl.env("HYPRCURSOR_THEME", "phinger-cursors-dark")
hl.env("XCURSOR_SIZE", "24")
hl.env("HYPRCURSOR_SIZE", "24")
hl.env("QT_QPA_PLATFORMTHEME", "qt6ct")
hl.env("GDK_BACKEND", "wayland")
hl.env("TERMINAL", "ghostty")
hl.env("XDG_DATA_HOME", home .. "/.local/share")

-------------------
---- AUTOSTART ----
-------------------
-- See https://wiki.hypr.land/configuring/core/autostart/
hl.on("hyprland.start", function ()
    hl.exec_cmd("dbus-update-activation-environment --systemd WAYLAND_DISPLAY XDG_CURRENT_DESKTOP TERMINAL")
    hl.exec_cmd("gnome-keyring-daemon --start --components=secrets")

    -- Polkit agent: prefer hyprpolkitagent, fallback to polkit-gnome
    hl.exec_cmd(
        "sh -c 'if systemctl --user cat hyprpolkitagent.service >/dev/null 2>&1 && systemctl --user start hyprpolkitagent; then "
        .. ":; "
        .. "elif [ -x /usr/lib/hyprpolkitagent ]; then exec /usr/lib/hyprpolkitagent; "
        .. "elif [ -x /usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1 ]; then "
        .. "exec /usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1; fi'"
    )

    -- Notifications: prefer SwayNC, fallback to Dunst
    hl.exec_cmd("sh -c 'if command -v swaync >/dev/null 2>&1; then swaync; elif command -v dunst >/dev/null 2>&1; then dunst; fi'")

    -- OSD, launcher daemon, color temperature & Hyprland plugins (start gracefully when installed)
    hl.exec_cmd("sh -c 'command -v swayosd-server >/dev/null 2>&1 && swayosd-server'")
    hl.exec_cmd("sh -c 'command -v hyprsunset >/dev/null 2>&1 && hyprsunset'")
    hl.exec_cmd("sh -c 'command -v vicinae >/dev/null 2>&1 && vicinae server'")
    hl.exec_cmd("sh -c 'command -v handy >/dev/null 2>&1 && handy --start-hidden'")
    hl.exec_cmd("sh -c 'command -v hyprpm >/dev/null 2>&1 && hyprpm reload -n'")

    hl.exec_cmd("hypridle & hyprpaper")
    hl.exec_cmd(home .. "/.config/hypr/scripts/waybar.sh")
    hl.exec_cmd(home .. "/.config/hypr/scripts/wallpaper-power-monitor.sh")
    hl.exec_cmd("sh -c 'systemctl --user start darkman.service 2>/dev/null || pgrep -x darkman >/dev/null || darkman run'")
    hl.exec_cmd("thunderbird")
end)

-----------------------
---- LOOK AND FEEL ----
-----------------------
-- Refer to https://wiki.hypr.land/configuring/core/config-options/
hl.config({
    xwayland = {
        force_zero_scaling = true,
    },

    general = {
        gaps_in          = 3,
        gaps_out         = 7,
        border_size      = 3,
        resize_on_border = true,
        col = {
            active_border   = { colors = { colors.active_border_start, colors.active_border_end }, angle = 45 },
            inactive_border = colors.inactive_border,
        },
        layout        = "dwindle",
        allow_tearing = false,
    },

    decoration = {
        -- Squircle corners (Hyprland 0.57+)
        rounding       = 10,
        rounding_power = 4.0,
        dim_modal      = true,

        blur = {
            enabled            = true,
            variant            = 0, -- kawase (crisp frosted glass, low GPU cost at 120Hz)
            size               = 10,
            passes             = 3,
            new_optimizations  = true,
            proportional       = false,
            noise              = 0.0117,
            contrast           = 0.92,
            brightness         = 1.0,
            vibrancy           = 0.25,
            vibrancy_darkness  = 0.0,
            popups             = true,
            popups_ignorealpha = 0.2,
        },

        shadow = {
            enabled      = true,
            range        = 12,
            render_power = 3,
            color        = colors.shadow,
        },

        -- Subtle Rainby accent inner glow (toggled off on battery/power-saver by power daemon)
        glow = {
            enabled        = true,
            range          = 10,
            render_power   = 3,
            color          = { colors = { colors.glow_start, colors.glow_end }, angle = 45 },
            color_inactive = "rgba(00000000)",
        },

        -- Tactile 120Hz window wobble (toggled off on battery/power-saver by power daemon)
        wobble = {
            enabled   = true,
            mesh      = 12,
            stiffness = 180,
            damping   = 10,
            mass      = 1.0,
            intensity = 0.35,
        },
    },

    render = {
        ctm_animation         = 2, -- smooth hyprsunset CTM transitions
        use_shader_blur_blend = false,
    },

    animations = {
        enabled = true,
    },

    dwindle = {
        preserve_split = true,
    },

    master = {
        new_status = "master",
    },

    scrolling = {
        fullscreen_on_one_column = true,
        column_width             = 0.5,
        explicit_column_widths   = "0.333, 0.5, 0.667, 1.0",
        direction                = "right",
        wrap_focus               = true,
    },

    misc = {
        force_default_wallpaper = -1,
        disable_hyprland_logo   = true,
        background_color        = colors.base,
    },

    layers = {
        allow_new_top_layers_over_existing_fullscreen = true,
    },

    input = {
        kb_layout  = "us,ru",
        kb_variant = "",
        kb_model   = "",
        kb_options = "grp:win_space_toggle",
        kb_rules   = "",

        follow_mouse = 1,
        sensitivity  = 0,

        touchpad = {
            natural_scroll = true,
        },
    },
})

--------------------
---- ANIMATIONS ----
--------------------
hl.curve("rainbyOut",    { type = "bezier", points = { {0.22, 1.0}, {0.36, 1.0} } })
hl.curve("almostLinear", { type = "bezier", points = { {0.5, 0.5},  {0.75, 1.0} } })
hl.curve("quick",        { type = "bezier", points = { {0.15, 0.0}, {0.1, 1.0}  } })
hl.curve("rainbySpring", { type = "spring", mass = 1.0, stiffness = 260.0, damping = 25.0 })

hl.animation({ leaf = "global",           enabled = true, speed = 8,    bezier = "default" })
hl.animation({ leaf = "windows",          enabled = true, speed = 5,    spring = "rainbySpring" })
hl.animation({ leaf = "windowsIn",        enabled = true, speed = 4.5,  spring = "rainbySpring", style = "popin 87%" })
hl.animation({ leaf = "windowsOut",       enabled = true, speed = 2.5,  bezier = "quick",        style = "popin 87%" })
hl.animation({ leaf = "border",           enabled = true, speed = 6,    bezier = "rainbyOut" })
hl.animation({ leaf = "borderangle",      enabled = true, speed = 8,    bezier = "default" })
hl.animation({ leaf = "fade",             enabled = true, speed = 3.5,  bezier = "quick" })
hl.animation({ leaf = "layers",           enabled = true, speed = 4,    bezier = "rainbyOut" })
hl.animation({ leaf = "layersIn",         enabled = true, speed = 4,    bezier = "rainbyOut",    style = "fade" })
hl.animation({ leaf = "layersOut",        enabled = true, speed = 2,    bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "workspaces",       enabled = true, speed = 4,    bezier = "rainbyOut",    style = "slide" })
hl.animation({ leaf = "specialWorkspace", enabled = true, speed = 4,    bezier = "rainbyOut",    style = "slidevert" })

------------------
---- GESTURES ----
------------------
hl.gesture({
    fingers   = 3,
    direction = "horizontal",
    action    = "workspace",
})

hl.gesture({
    fingers        = 3,
    direction      = "vertical",
    action         = "special",
    workspace_name = "magic",
})

-----------------
---- DEVICES ----
-----------------
hl.device({
    name        = "epic-mouse-v1",
    sensitivity = -0.5,
})

-------------------------
---- WORKSPACE RULES ----
-------------------------
-- Example per-workspace scrolling layout (also toggleable live with SUPER + T):
-- hl.workspace_rule({ workspace = "9", layout = "scrolling" })

---------------------
---- LAYER RULES ----
---------------------
local frosted_layers = {
    { name = "blur-waybar",         namespace = "^waybar$",                     ignore_alpha = 0.2 },
    { name = "blur-rofi",           namespace = "^rofi$",                       ignore_alpha = 0.2 },
    { name = "blur-swaync-cc",      namespace = "^swaync-control-center$",      ignore_alpha = 0.2 },
    { name = "blur-swaync-notif",   namespace = "^swaync-notification-window$", ignore_alpha = 0.2 },
    { name = "blur-swayosd",        namespace = "^swayosd$",                    ignore_alpha = 0.5 },
    { name = "blur-vicinae",        namespace = "^vicinae$",                    ignore_alpha = 0.2 },
    { name = "blur-notifications",  namespace = "^notifications$",              ignore_alpha = 0.2 },
}

for _, lr in ipairs(frosted_layers) do
    hl.layer_rule({
        name         = lr.name,
        match        = { namespace = lr.namespace },
        blur         = true,
        blur_popups  = true,
        ignore_alpha = lr.ignore_alpha,
    })
end

----------------------
---- WINDOW RULES ----
----------------------
-- Global Maximize Event Suppression
hl.window_rule({
    name           = "suppress-maximize-events",
    match          = { class = ".*" },
    suppress_event = "maximize",
})

-- Idle Inhibition
hl.window_rule({
    name         = "idle-inhibit-fullscreen",
    match        = { fullscreen = true },
    idle_inhibit = "fullscreen",
})

-- Picture-in-Picture
hl.window_rule({
    name           = "pip-overlay",
    match          = { title = "Picture-in-Picture" },
    float          = true,
    pin            = true,
    suppress_event = "fullscreen maximize",
})

-- Hide sensitive password managers & auth dialogs from screen sharing / recordings
hl.window_rule({
    name            = "noscreenshare-sensitive",
    match           = {
        class = "(?i)^(bitwarden|org\\.keepassxc\\.keepassxc|keepassxc|1password|polkit-gnome-authentication-agent-1|hyprpolkitagent|org\\.gnome\\.seahorse\\.application|seahorse)$",
    },
    no_screen_share = true,
})

-- Floating centered Ghostty TUI control panels (wiremix, bluetui, impala, btop, etc.)
hl.window_rule({
    name   = "rainby-tui-float",
    match  = { class = "^com\\.rainby\\.tui-float$" },
    float  = true,
    center = true,
    size   = "820 560",
})

-- Floating centered Satty screenshot annotator
hl.window_rule({
    name   = "satty-float",
    match  = { class = "^(com\\.gabm\\.satty|satty)$" },
    float  = true,
    center = true,
})

-----------------
---- PLUGINS ----
-----------------
-- Hyprland 0.57 Lua hl.config() only accepts built-in schema keys; dynamic plugins
-- (such as VirtCode/hypr-dynamic-cursors, loaded via `hyprpm reload -n` in autostart)
-- run cleanly with their built-in defaults (mode = "tilt", limit = 5000, shake = true).

---------------------
---- KEYBINDINGS ----
---------------------
local mainMod    = "SUPER"
local terminal   = "ghostty"
local browser    = "firefox-beta"
local explorer   = "nautilus"
local launcher   = "sh -c 'if command -v vicinae >/dev/null 2>&1; then exec vicinae toggle; else exec bash \"" .. home .. "/.config/rofi/bin/launcher\"; fi'"
local rice_menu  = "sh -c 'if [ -x \"" .. home .. "/.config/rofi/bin/rice-menu\" ]; then exec bash \"" .. home .. "/.config/rofi/bin/rice-menu\"; else exec bash \"" .. home .. "/.config/rofi/bin/launcher\"; fi'"
local powermenu  = "bash \"" .. home .. "/.config/rofi/bin/powermenu\""
local screenshot = "bash \"" .. home .. "/.config/rofi/bin/screenshot\""
local notif_cc   = "sh -c 'if command -v swaync-client >/dev/null 2>&1; then swaync-client -t -sw; elif command -v dunstctl >/dev/null 2>&1; then dunstctl history-pop; fi'"
local dictation  = "sh -c 'command -v handy >/dev/null 2>&1 && exec handy --toggle-transcription'"

-- App Launchers & Window Management
hl.bind(mainMod .. " + Q",         hl.dsp.exec_cmd(terminal))
hl.bind(mainMod .. " + W",         hl.dsp.exec_cmd(browser))
hl.bind(mainMod .. " + E",         hl.dsp.exec_cmd(explorer))
hl.bind(mainMod .. " + R",         hl.dsp.exec_cmd(launcher))
hl.bind(mainMod .. " + SHIFT + R", hl.dsp.exec_cmd(rice_menu))
hl.bind(mainMod .. " + M",         hl.dsp.exec_cmd(powermenu))
hl.bind(mainMod .. " + N",         hl.dsp.exec_cmd(notif_cc))
hl.bind(mainMod .. " + print",     hl.dsp.exec_cmd(screenshot))
hl.bind(mainMod .. " + C",         hl.dsp.window.close())
hl.bind(mainMod .. " + ESCAPE",    hl.dsp.exit())
hl.bind(mainMod .. " + D",         hl.dsp.window.pseudo())
hl.bind(mainMod .. " + F",         hl.dsp.window.float({ action = "toggle" }))
hl.bind(mainMod .. " + S",         hl.dsp.layout("togglesplit"))
hl.bind(mainMod .. " + V",         hl.dsp.window.fullscreen())

-- Toggle active workspace layout between dwindle and Hyprland 0.57 scrolling layout
hl.bind(mainMod .. " + T", function ()
    local ws = hl.get_active_workspace()
    if not ws or not ws.id then return end
    local next_layout = (ws.tiled_layout == "scrolling") and "dwindle" or "scrolling"
    hl.exec_cmd("hyprctl keyword workspace '" .. tostring(ws.id) .. ",layout:" .. next_layout .. "'")
end)

-- Focus with arrow keys
hl.bind(mainMod .. " + left",  hl.dsp.focus({ direction = "left" }))
hl.bind(mainMod .. " + right", hl.dsp.focus({ direction = "right" }))
hl.bind(mainMod .. " + up",    hl.dsp.focus({ direction = "up" }))
hl.bind(mainMod .. " + down",  hl.dsp.focus({ direction = "down" }))

-- Focus with HJKL
hl.bind(mainMod .. " + H", hl.dsp.focus({ direction = "left" }))
hl.bind(mainMod .. " + L", hl.dsp.focus({ direction = "right" }))
hl.bind(mainMod .. " + K", hl.dsp.focus({ direction = "up" }))
hl.bind(mainMod .. " + J", hl.dsp.focus({ direction = "down" }))

-- Workspaces 1-10
for i = 1, 10 do
    local key = i % 10 -- 10 maps to key 0
    hl.bind(mainMod .. " + " .. key,         hl.dsp.focus({ workspace = i }))
    hl.bind(mainMod .. " + SHIFT + " .. key, hl.dsp.window.move({ workspace = i }))
end

-- Relative workspace navigation (SUPER+N is SwayNC; use SUPER+[/] and SUPER+P / SHIFT+N/P)
hl.bind(mainMod .. " + SHIFT + N",     hl.dsp.window.move({ workspace = "e+1" }))
hl.bind(mainMod .. " + SHIFT + P",     hl.dsp.window.move({ workspace = "e-1" }))
hl.bind(mainMod .. " + bracketright",  hl.dsp.focus({ workspace = "e+1" }))
hl.bind(mainMod .. " + bracketleft",   hl.dsp.focus({ workspace = "e-1" }))
hl.bind(mainMod .. " + P",             hl.dsp.focus({ workspace = "e-1" }))

-- Special workspace (scratchpad)
hl.bind(mainMod .. " + A",         hl.dsp.workspace.toggle_special("magic"))
hl.bind(mainMod .. " + SHIFT + A", hl.dsp.window.move({ workspace = "special:magic" }))

-- Mouse scroll through workspaces
hl.bind(mainMod .. " + mouse_down", hl.dsp.focus({ workspace = "e+1" }))
hl.bind(mainMod .. " + mouse_up",   hl.dsp.focus({ workspace = "e-1" }))

-- Mouse drag/resize
hl.bind(mainMod .. " + mouse:272", hl.dsp.window.drag(),   { mouse = true })
hl.bind(mainMod .. " + mouse:273", hl.dsp.window.resize(), { mouse = true })

-- Brightness control (SwayOSD when running, else brightnessctl)
hl.bind(
    "XF86MonBrightnessUp",
    hl.dsp.exec_cmd("sh -c 'if pgrep -x swayosd-server >/dev/null 2>&1 && command -v swayosd-client >/dev/null 2>&1; then swayosd-client --brightness raise; else brightnessctl -e4 -n2 set 5%+; fi'"),
    { locked = true, repeating = true }
)
hl.bind(
    "XF86MonBrightnessDown",
    hl.dsp.exec_cmd("sh -c 'if pgrep -x swayosd-server >/dev/null 2>&1 && command -v swayosd-client >/dev/null 2>&1; then swayosd-client --brightness lower; else brightnessctl -e4 -n2 set 5%-; fi'"),
    { locked = true, repeating = true }
)

-- Volume and Media Control (SwayOSD when running, else scripts/volume & wpctl)
hl.bind(
    "XF86AudioRaiseVolume",
    hl.dsp.exec_cmd("sh -c 'if pgrep -x swayosd-server >/dev/null 2>&1 && command -v swayosd-client >/dev/null 2>&1; then swayosd-client --output-volume raise; else \"" .. home .. "/.config/hypr/scripts/volume\" --inc; fi'"),
    { locked = true, repeating = true }
)
hl.bind(
    "XF86AudioLowerVolume",
    hl.dsp.exec_cmd("sh -c 'if pgrep -x swayosd-server >/dev/null 2>&1 && command -v swayosd-client >/dev/null 2>&1; then swayosd-client --output-volume lower; else \"" .. home .. "/.config/hypr/scripts/volume\" --dec; fi'"),
    { locked = true, repeating = true }
)
hl.bind(
    "XF86AudioMute",
    hl.dsp.exec_cmd("sh -c 'if pgrep -x swayosd-server >/dev/null 2>&1 && command -v swayosd-client >/dev/null 2>&1; then swayosd-client --output-volume mute-toggle; else \"" .. home .. "/.config/hypr/scripts/volume\" --toggle; fi'"),
    { locked = true, repeating = true }
)
hl.bind(
    "XF86AudioMicMute",
    hl.dsp.exec_cmd("sh -c 'if pgrep -x swayosd-server >/dev/null 2>&1 && command -v swayosd-client >/dev/null 2>&1; then swayosd-client --input-volume mute-toggle; else wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle; fi'"),
    { locked = true, repeating = true }
)

hl.bind("XF86AudioPlay",  hl.dsp.exec_cmd("playerctl play-pause"), { locked = true })
hl.bind("XF86AudioPause", hl.dsp.exec_cmd("playerctl play-pause"), { locked = true })
hl.bind("XF86AudioNext",  hl.dsp.exec_cmd("playerctl next"),       { locked = true })
hl.bind("XF86AudioPrev",  hl.dsp.exec_cmd("playerctl previous"),   { locked = true })

-- Color picker
hl.bind(mainMod .. " + X", hl.dsp.exec_cmd("hyprpicker -a"))

-- Voice dictation (Handy, when installed)
hl.bind(mainMod .. " + SHIFT + D", hl.dsp.exec_cmd(dictation))

-- Screenshots (grimblast -> satty annotation when installed, else grimblast copysave)
hl.bind("print",         hl.dsp.exec_cmd(home .. "/.config/hypr/scripts/screenshot.sh screen"))
hl.bind("SHIFT + print", hl.dsp.exec_cmd(home .. "/.config/hypr/scripts/screenshot.sh area"))
