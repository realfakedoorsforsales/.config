#!/bin/sh
# Gets the latest release of frostmonad and starts its installer:
#   wget -qO- https://raw.githubusercontent.com/realfakedoorsforsales/frostmonad/main/get.sh | sh
# It installs git if it is missing (sudo), clones into ~/frostmonad, and runs
# ./install.sh there, which asks before it changes anything. Run again later, it
# updates to the newest release.
#   FROSTMONAD_DIR   another folder than ~/frostmonad
#   FROSTMONAD_REPO  another copy of the repository (a fork, the tests)
set -eu

stop() { echo "!! $1" >&2; exit 1; }

# all in a function: a download cut off halfway runs nothing
main() {
  repo=${FROSTMONAD_REPO:-https://github.com/realfakedoorsforsales/frostmonad.git}
  dir=${FROSTMONAD_DIR:-$HOME/frostmonad}
  [ "$(id -u)" != 0 ] || stop "run it as yourself, without sudo: it asks for sudo where it needs it"
  system=$(. "${XM_ROOT:-}/etc/os-release" 2>/dev/null; echo "${ID:-unknown} ${VERSION_ID:-}")
  [ "$system" = 'ubuntu 26.04' ] || stop "this is $system; the setup is made for Ubuntu 26.04 only. Nothing was changed"

  if ! command -v git >/dev/null; then
    echo ":: installing git (sudo asks for your password)"
    sudo apt-get update
    sudo apt-get install -y git
  fi
  tag=$(git ls-remote --tags --refs --sort=-v:refname "$repo" 'v*' | sed -n '1s,.*refs/tags/,,p')
  [ -n "$tag" ] || stop "no release found at $repo (is the network up?)"

  if [ -e "$dir/.git" ]; then
    [ -z "$(git -C "$dir" status --porcelain)" ] ||
      stop "$dir has changes of your own: commit them or put them away, then run this again"
    echo ":: updating $dir to $tag"
    git -C "$dir" fetch -q --depth 1 "$repo" "refs/tags/$tag:refs/tags/$tag" 2>/dev/null || true   # there already
    git -C "$dir" -c advice.detachedHead=false checkout -q "$tag"
  elif [ -e "$dir" ]; then
    stop "$dir is there already and isn't this repository: set FROSTMONAD_DIR to another folder"
  else
    echo ":: getting $tag into $dir"
    # not clone --branch: for an annotated tag git warns that it "is not a commit!"
    git init -q -b main "$dir"
    git -C "$dir" remote add origin "$repo"
    git -C "$dir" fetch -q --depth 1 origin "refs/tags/$tag:refs/tags/$tag"
    git -C "$dir" -c advice.detachedHead=false checkout -q "$tag"
  fi
  cd "$dir"
  # sh reads this script from the pipe: the installer's questions need the terminal
  if [ -z "${XM_NO_TTY:-}" ] && (: </dev/tty) 2>/dev/null; then exec ./install.sh "$@" </dev/tty; fi
  exec ./install.sh "$@"
}
main "$@"
