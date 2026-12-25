return {
  {
    dir = vim.fn.expand("~/.dotfiles/themes/rainby/powering/nvim"),
    name = "rainby",
    lazy = false,
    priority = 1000,
    opts = {
      style = "dark",
      light_style = "light",
      transparent = true,
      dim_inactive = true,
      styles = {
        sidebars = "transparent",
        floats = "transparent",
        comments = { italic = true },
      },
      on_highlights = function(hl, c)
        hl.CursorLineNr = { fg = c.blue, bold = true }
        hl.LspInlayHint = { fg = c.dark3, bg = "NONE" }
      end,
    },
  },
}
