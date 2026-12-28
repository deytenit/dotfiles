return {
  {
    "folke/snacks.nvim",
    opts = function(_, opts)
      opts.styles = vim.tbl_deep_extend("keep", opts.styles or {}, require("rainby.groups.snacks").styles)

      local header = [[
 __ __  ____  __ __  ____   ____  __    __  __    __ 
|  |  ||    ||  |  ||    | /    ||  |__|  ||  |__|  |
|  ~  | |  | |  ~  | |  | |  o  ||  |  |  ||  |  |  |
|___, | |  | |___, | |  | |  _  |\  `  '  /\  `  '  /
|____/ |____||____/ |____||__|__|  \_/\_/    \_/\_/  
      ]]

      opts.dashboard.preset.header = header
      opts.dashboard.sections = {
        { section = "header" },
        { section = "keys", gap = 1, padding = 1 },
        { pane = 2, icon = " ", title = "Recent Files", section = "recent_files", indent = 2, padding = 1 },
        { pane = 2, icon = " ", title = "Projects", section = "projects", indent = 2, padding = 1 },
        {
          pane = 2,
          icon = " ",
          title = "Git Status",
          section = "terminal",
          enabled = function()
            return Snacks.git.get_root() ~= nil
          end,
          cmd = "git status --short --branch --renames",
          height = 5,
          padding = 1,
          ttl = 5 * 60,
          indent = 3,
        },
        { section = "startup" }
      }
    end,
    keys = {
      {
        "<leader>sg",
        LazyVim.pick("live_grep", { root = false }),
        desc = "Grep (cfd)"
      },
      {
        "<leader>sG",
        function()
          LazyVim.pick("live_grep", { cwd = vim.fn.expand("%:p:h") })()
        end,
        desc = "Grep (cwd)"
      },
      {
        "<leader>ff",
        LazyVim.pick("files", { root = false }),
        desc = "Find Files (cfd)"
      },
      {
        "<leader>fF",
        function()
          LazyVim.pick("files", { cwd = vim.fn.expand("%:p:h") })()
        end,
        desc = "Find Files (cwd)"
      },
      {
        "<leader><space>",
        function()
          LazyVim.pick("files", { cwd = vim.fn.expand("%:p:h") })()
        end,
        desc = "Find Files (cwd)"
      },
    },
  },
}

