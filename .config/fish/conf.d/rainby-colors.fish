# Rainby-adaptive Fish syntax highlighting using semantic ANSI color names only.
# Adapts automatically to both Rainby Dark and Rainby Light terminal palettes.

set --global fish_color_normal normal
set --global fish_color_command blue
set --global fish_color_keyword magenta
set --global fish_color_quote yellow
set --global fish_color_redirection cyan --bold
set --global fish_color_end green
set --global fish_color_error red --bold
set --global fish_color_param cyan
set --global fish_color_option brblue
set --global fish_color_comment brblack --italics
set --global fish_color_operator brcyan
set --global fish_color_escape brcyan
set --global fish_color_autosuggestion brblack
set --global fish_color_cwd green
set --global fish_color_cwd_root red
set --global fish_color_user brgreen
set --global fish_color_host normal
set --global fish_color_host_remote yellow
set --global fish_color_status red
set --global fish_color_valid_path --underline
set --global fish_color_cancel -r
set --global fish_color_history_current --bold
set --global fish_color_selection --reverse
set --global fish_color_search_match brwhite --background=brblack

set --global fish_pager_color_completion normal
set --global fish_pager_color_description yellow --italics
set --global fish_pager_color_prefix normal --bold --underline
set --global fish_pager_color_progress brwhite --background=brblack
set --global fish_pager_color_selected_background --reverse
