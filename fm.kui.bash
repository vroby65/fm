# The file manager owns input and terminal modes. KittyUI owns the graphical frame.

kui_start() {
    local bundled=${BASH_SOURCE[0]%/*}/kittyui renderer=${KITTYUI:-}
    if [[ -z $renderer && -x $bundled ]]; then renderer=$bundled; fi
    renderer=${renderer:-kittyui}
    if [[ $renderer == kittyui ]] && ! command -v kittyui >/dev/null 2>&1; then
        renderer=$HOME/.local/bin/kittyui
    fi
    if ! command -v "$renderer" >/dev/null 2>&1; then
        printf 'fm.kui: install KittyUI with --grid-stream support.\n' >&2
        return 1
    fi
    coproc KUI_RENDERER { exec "$renderer" --grid-stream; }
    kui_pid=${KUI_RENDERER_PID:-}
    if [[ -z $kui_pid || ! -v KUI_RENDERER[0] ]]; then
        printf 'fm.kui: could not start the KittyUI grid renderer.\n' >&2
        return 1
    fi
    exec {kui_input}>&"${KUI_RENDERER[1]}" {kui_output}<&"${KUI_RENDERER[0]}"
    local answer
    if ! IFS= read -r -u "$kui_output" answer || [[ $answer != ready ]]; then
        printf 'fm.kui: could not start the KittyUI grid renderer.\n' >&2
        return 1
    fi
}

kui_stop() {
    trap '' PIPE
    if [[ -v kui_input ]]; then
        printf '%s\n' quit >&"$kui_input"
        exec {kui_input}>&- {kui_output}<&-
    fi
    if [[ -n ${kui_pid:-} ]]; then wait "$kui_pid" 2>/dev/null || :; fi
}

kui_send() {
    printf '%s\n' "$1" >&"$kui_input" || exit 1
}

kui_ack() {
    local answer status
    while :; do
        if IFS= read -r -u "$kui_output" answer; then
            [[ $answer == ok ]] || exit 1
            return
        else
            status=$?
            (( status > 128 )) || exit 1
        fi
    done
}

declare -a kui_runs=()
kui_row=1 kui_column=1 kui_caret=null kui_dirty=0 kui_reset=0

kui_write() {
    local style=$1 text padding length
    shift
    if [[ $1 == '%-*s' ]]; then
        padding=$(($2-${#3}))
        (( padding < 0 )) && padding=0
        printf -v text '%s%*s' "$3" "$padding" ''
    else
        printf -v text "$@"
    fi
    (( kui_row >= 1 && kui_row <= rows && kui_column >= 1 && kui_column <= cols )) || return 0
    length=${#text}
    (( length )) || return 0
    text=${text//\\/\\\\}
    text=${text//\"/\\\"}
    text=${text//$'\n'/\\n}
    text=${text//$'\r'/\\r}
    text=${text//$'\t'/\\t}
    kui_runs+=("[$kui_row,$kui_column,\"$style\",\"$text\"]")
    kui_column=$((kui_column+length))
    kui_dirty=1
}

kui_present() {
    (( kui_dirty )) || return 0
    local start IFS=,
    local -a batch
    if (( kui_reset )); then kui_send reset; kui_reset=0; fi
    for ((start=0; start<${#kui_runs[@]} || start==0; start+=180)); do
        batch=("${kui_runs[@]:start:180}")
        kui_send "root = CellGrid($cols,$rows,[${batch[*]}],$kui_caret)"
    done
    kui_runs=()
    kui_dirty=0
    kui_send paint
    kui_ack
}

kui_hide() {
    kui_runs=()
    kui_dirty=0
    kui_caret=null
    kui_send hide
    kui_ack
}
