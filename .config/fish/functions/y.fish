function y --description "Open Yazi and cd to the last visited directory on exit"
    if not type -q yazi
        echo "y: yazi is not installed" >&2
        return 127
    end

    set -l tmp (mktemp -t "yazi-cwd.XXXXXX")
    command yazi $argv --cwd-file="$tmp"
    set -l cwd
    if read -z cwd < "$tmp"; and test -n "$cwd"; and test "$cwd" != "$PWD"
        builtin cd -- "$cwd"
    end
    rm -f -- "$tmp"
end
