# shellcheck shell=bash
# One bash history for every terminal, and Ctrl+R to search it (fzf).
# ~/.bashrc loads this in its last line (install.sh puts it there).
#
# A file of its own, and HISTFILE empty: ~/.bashrc sets HISTFILESIZE=2000, and
# bash cuts HISTFILE to that at once, in every new shell and each time ~/.bashrc
# is loaded again. So the file is only ever named here. install.sh copied the
# old commands over.
__history_file=~/.local/state/bash/history
[[ -d ${__history_file%/*} ]] || mkdir -p "${__history_file%/*}"
HISTFILE=
HISTSIZE=-1 HISTFILESIZE=-1   # no limit
HISTCONTROL=ignoreboth        # a command typed after a space is not kept
# Set, so the time of each command is saved; empty, so `history` prints as
# before (the "alert" alias in ~/.bashrc reads the command from it).
HISTTIMEFORMAT=

__history_save() { history -a "$__history_file"; }

if [[ -z $(history 1) ]]; then   # a new shell: ↑ starts from what's there
  if [[ -s $__history_file ]]; then history -r "$__history_file"; fi
else   # one that was open before this file: only its own commands go in
  __history_save
fi

# Each command is written as soon as it's done, not when the terminal closes.
# Last in line: starship and zoxide look at $? before it.
[[ ${PROMPT_COMMAND[*]} == *__history_save* ]] || PROMPT_COMMAND+=(__history_save)
# ... and one still running when its terminal closes (HISTFILE did that)
[[ -n $(trap -p EXIT) ]] || trap __history_save EXIT

# Every command once, the newest first: time, tab, command, NUL (a command may
# have several lines). Time 0 = from before times were kept: left blank.
__history_list() {
  awk '
    BEGIN { n = 0 }
    /^#[0-9]+$/ { at[++n] = substr($0, 2); next }
    n in cmd { cmd[n] = cmd[n] "\n" $0; next }
    { cmd[n] = $0 }
    END {
      for (i = n; i >= 0; i--) {
        if (!(i in cmd)) continue
        sub(/\n+$/, "", cmd[i])   # bash ends a here-document with an empty line
        if (seen[cmd[i]]++) continue
        printf "%16s\t%s%c", (at[i] > 0 ? strftime("%Y-%m-%d %H:%M", at[i]) : ""), cmd[i], 0
      }
    }' "$__history_file"
}

# Ctrl+R: what you typed so far is the search; Enter puts the command on the
# prompt (it doesn't run it), Escape leaves the prompt as it was. It reads the
# file, so ↑ keeps to this terminal's own commands.
__history_search() {
  local pick
  pick=$(__history_list | fzf --read0 --scheme=history --delimiter='\t' --nth=2.. \
    --query="$READLINE_LINE" --height=50% --tabstop=2 --prompt='history> ' \
    --color=light --no-multi) || return 0
  READLINE_LINE=${pick#*$'\t'}
  READLINE_POINT=0x7fffffff   # the end of the line
}

# without fzf Ctrl+R stays bash's own
if command -v fzf >/dev/null; then bind -x '"\C-r": __history_search'; fi
