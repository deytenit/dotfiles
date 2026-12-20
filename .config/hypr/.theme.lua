-- Rainby Dark palette for Hyprland Lua configuration
local colors = {
    mode = "dark",

    -- Surfaces & Neutrals
    base     = "rgb(262626)", -- neutral-950
    surface0 = "rgb(3D3D3D)", -- neutral-900
    surface1 = "rgb(454545)", -- neutral-800
    border   = "rgb(4F4F4F)", -- neutral-700
    muted    = "rgb(888888)", -- neutral-400
    subtext  = "rgb(B0B0B0)", -- neutral-300
    text     = "rgb(F6F6F6)", -- neutral-50

    -- Spectral Accents (400 shade for vivid contrast on dark canvas)
    red    = "rgb(FD876C)", -- red-400
    orange = "rgb(FB9B3C)", -- orange-400
    yellow = "rgb(F9DB16)", -- yellow-400
    green  = "rgb(B6D167)", -- green-400
    cyan   = "rgb(45B6CB)", -- cyan-400
    blue   = "rgb(5F9EFB)", -- blue-400
    violet = "rgb(837FFA)", -- violet-400

    -- Semantic Accent Roles
    accent           = "rgb(5F9EFB)", -- blue-400
    accent_secondary = "rgb(837FFA)", -- violet-400
    accent_fg        = "rgb(262626)", -- neutral-950

    -- Ready-to-use Hyprland RGBA Strings
    active_border_start = "rgba(5F9EFBFF)", -- blue-400 @ 100%
    active_border_end   = "rgba(837FFAFF)", -- violet-400 @ 100%
    inactive_border     = "rgba(4F4F4FCC)", -- neutral-700 @ 80%
    glow_start          = "rgba(5F9EFB99)", -- blue-400 @ 60%
    glow_end            = "rgba(837FFA99)", -- violet-400 @ 60%
    shadow              = "rgba(262626CC)", -- neutral-950 @ 80%
}

return colors
