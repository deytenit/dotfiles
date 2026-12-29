set fish_greeting ""

set -gx FZF_DEFAULT_COMMAND 'fd --type f --hidden --follow --exclude .git'
set -gx GPG_TTY $(tty)
if type -q nvim
  set -gx EDITOR nvim
end
if type -q ghostty
  set -gx TERMINAL ghostty
end

set -gx AGY_CLI_DISABLE_AUTO_UPDATE true

source $HOME/.config/fish/aliases.fish
source $HOME/.config/fish/functions.fish

# pnpm
set -gx PNPM_HOME "$HOME/.local/share/pnpm"
if test -d $PNPM_HOME
  set -gx PATH "$PNPM_HOME/bin" $PATH
end
# pnpm end

# fnm
set -gx FNM_HOME "$HOME/.local/share/fnm"
if test -d $FNM_HOME
  set -gx PATH "$FNM_HOME" $PATH
  fnm env --shell fish | source
end
# fnm end

# cargo
set -gx CARGO_HOME "$HOME/.cargo/bin"
if test -d $CARGO_HOME
  set -gx PATH "$CARGO_HOME" $PATH
end
# cargo end

# local
if not contains $HOME/.local/bin $PATH
    set -gx PATH $HOME/.local/bin $PATH
end
# local end

if status is-interactive
  if type -q zoxide
    zoxide init fish | source
  end

  if type -q atuin
    atuin init fish --disable-up-arrow | source
  end

  bind ctrl-backspace backward-kill-word
  bind alt-e edit_command_buffer
end

if test -f $HOME/.config/fish/.config.local.fish
  source $HOME/.config/fish/.config.local.fish
end
