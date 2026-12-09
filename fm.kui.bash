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

declare -a kui_runs=() kui_chrome=() kui_selection=() kui_popup=()
kui_row=1 kui_column=1 kui_caret=null kui_dirty=0 kui_reset=0

kui_theme() {
    local name
    local -A palette=(
        [dialog]='38;2;223;233;246' [dialog_title]='1;38;2;243;249;255'
        [dialog_focus]='1;38;2;240;255;251' [panel]='38;2;218;228;241'
        [header]='1;38;2;154;177;207' [title]='1;38;2;236;245;255'
        [dir]='1;38;2;133;222;213' [exec]='38;2;147;214;164'
        [link]='38;2;161;193;251' [badlink]='38;2;255;154;155'
        [marked]='1;38;2;255;218;145' [cursor]='1;38;2;239;255;252'
        [mark_cursor]='1;38;2;255;227;164' [status]='38;2;161;179;203'
        [notice]='38;2;225;237;252' [footer]='38;2;224;236;250'
        [hotkey]='1;38;2;140;229;220'
    )
    for name in "${!palette[@]}"; do
        if [[ ${colors[$name]} == "${default_colors[$name]}" ]]; then
            printf -v "CLR_${name^^}" '%s' "${palette[$name]}"
        fi
    done
}

kui_surface() {
    local -n surface_layer=$1
    local role=$2 top=$3 left=$4 height=$5 width=$6 fill stroke radius mono_fill mono_stroke
    case $role in
        canvas)    fill=0b1019; stroke='';     radius=0;  mono_fill=101010; mono_stroke='' ;;
        panel)     fill=151f2f; stroke=2d3f57; radius=15; mono_fill=222222; mono_stroke=555555 ;;
        active)    fill=182639; stroke=528d8a; radius=15; mono_fill=292929; mono_stroke=999999 ;;
        toolbar)   fill=121b29; stroke=2b3c52; radius=14; mono_fill=202020; mono_stroke=555555 ;;
        selection) fill=214e56; stroke=4c858a; radius=7;  mono_fill=454545; mono_stroke=929292 ;;
        button)    fill=23354d; stroke=3b516c; radius=7;  mono_fill=353535; mono_stroke=777777 ;;
        primary)   fill=236f68; stroke=71bcb1; radius=7;  mono_fill=505050; mono_stroke=b0b0b0 ;;
        popup)     fill=233247; stroke=667e98; radius=16; mono_fill=323232; mono_stroke=aaaaaa ;;
        field)     fill=131f2f; stroke=4a637e; radius=7;  mono_fill=181818; mono_stroke=757575 ;;
        focus)     fill=142c3c; stroke=7cc8bd; radius=7;  mono_fill=222222; mono_stroke=dddddd ;;
        rule)      fill=48637d; stroke='';     radius=0;  mono_fill=747474; mono_stroke='' ;;
    esac
    if (( ! USE_COLOR )); then fill=$mono_fill stroke=$mono_stroke; fi
    if [[ -n $stroke ]]; then stroke="\"#$stroke\""; else stroke=null; fi
    surface_layer+=("Surface($top,$left,$height,$width,\"#$fill\",$stroke,$radius)")
}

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
    local surfaces=null
    if (( kui_reset )); then kui_send reset; kui_reset=0; fi
    for ((start=0; start<${#kui_runs[@]} || start==0; start+=180)); do
        batch=("${kui_runs[@]:start:180}")
        if (( start+180 >= ${#kui_runs[@]} )); then
            local -a layers=("${kui_chrome[@]}" "${kui_selection[@]}" "${kui_popup[@]}")
            surfaces="[${layers[*]}]"
        fi
        kui_send "root = CellGrid($cols,$rows,[${batch[*]}],$kui_caret,$surfaces)"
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
