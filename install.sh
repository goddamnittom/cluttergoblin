#!/bin/sh
# cluttergoblin installer.
#
#   curl -fsSL https://raw.githubusercontent.com/goddamnittom/cluttergoblin/main/install.sh | sh
#
# Downloads the tool, makes sure a Python 3.11+ is around (the only dependency),
# installs it to ~/.local/bin/cluttergoblin, and then actually runs it once on a
# scratch folder so "installed" means installed.
#
# Knobs, all optional:
#   CLUTTERGOBLIN_VERSION  git ref to install (default: main)
#   CLUTTERGOBLIN_BIN      where the command goes (default: ~/.local/bin)
#   CLUTTERGOBLIN_HOME     where the files live (default: ~/.local/share/cluttergoblin)
#   CLUTTERGOBLIN_PY       use this interpreter if it is 3.11+
#
#   sh install.sh --uninstall   removes both of the above
#
# POSIX sh on purpose, no bashisms: this runs fine piped into sh, dash, or bash.

set -eu

SLUG="goddamnittom/cluttergoblin"
REVISION="${CLUTTERGOBLIN_VERSION:-main}"
HOME_DIR="${CLUTTERGOBLIN_HOME:-$HOME/.local/share/cluttergoblin}"
BIN_DIR="${CLUTTERGOBLIN_BIN:-$HOME/.local/bin}"
TOOL="$BIN_DIR/cluttergoblin"

info() { printf '  %s\n' "$*"; }
step() { printf '\n%s\n' "$*"; }
die()  { printf '\n%s\n' "install failed: $*" >&2; exit 1; }

if [ "${1:-}" = "--uninstall" ]; then
  rm -f "$TOOL"
  rm -rf "$HOME_DIR"
  rmdir "$BIN_DIR" 2>/dev/null || true
  printf 'removed %s and %s\n' "$TOOL" "$HOME_DIR"
  exit 0
fi

# ---------- 1. python 3.11+, the only dependency ----------

py_ok() {
  # $1 interpreter, $2 how we call it (path or "py -3"). Prints version if it qualifies.
  [ -n "$1" ] || return 1
  "$1" -c 'import sys, tomllib; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1 || return 1
  "$1" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])'
}

find_python() {
  candidates="${CLUTTERGOBLIN_PY:-}"
  for name in python3.14 python3.13 python3.12 python3.11 python3 python; do
    p=$(command -v "$name" 2>/dev/null || true)
    [ -n "$p" ] || continue
    candidates="$candidates $p"
  done
  for p in $candidates; do
    if v=$(py_ok "$p"); then
      PYTHON="$p"
      PY_VERSION="$v"
      return 0
    fi
  done
  return 1
}

install_python_hint() {
  printf '\n  want:  python 3.11 or newer (this tool uses the stdlib tomllib)\n'
  printf '  got:   %s\n' "$(python3 --version 2>/dev/null || echo 'no python3 on PATH')"
  printf '  fix:   install python 3.11+ and re-run this script\n'
  case "$(uname -s)" in
    Darwin) printf '         brew install python@3.12\n' ;;
    Linux)
      printf '         debian/ubuntu: sudo apt-get install -y python3\n'
      printf '         fedora:        sudo dnf install -y python3\n'
      printf '         arch:          sudo pacman -S --needed python\n'
      ;;
  esac
}

install_python() {
  if command -v brew >/dev/null 2>&1; then
    info "found no python 3.11+, installing with homebrew"
    brew install python@3.12 >/dev/null 2>&1 || true
  elif command -v apt-get >/dev/null 2>&1; then
    info "found no python 3.11+, installing with apt"
    SUDO=""; [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1 && SUDO="sudo"
    $SUDO apt-get install -y python3 >/dev/null 2>&1 || true
  elif command -v dnf >/dev/null 2>&1; then
    info "found no python 3.11+, installing with dnf"
    SUDO=""; [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1 && SUDO="sudo"
    $SUDO dnf install -y python3 >/dev/null 2>&1 || true
  elif command -v pacman >/dev/null 2>&1; then
    info "found no python 3.11+, installing with pacman"
    SUDO=""; [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1 && SUDO="sudo"
    $SUDO pacman -S --needed --noconfirm python >/dev/null 2>&1 || true
  else
    info "no package manager I recognise, leaving python alone"
  fi
}

step "cluttergoblin -> $TOOL"

if find_python; then
  info "python $PY_VERSION at $PYTHON"
else
  install_python
  if find_python; then
    info "python $PY_VERSION at $PYTHON"
  else
    install_python_hint
    die "no python 3.11+"
  fi
fi

# ---------- 2. download ----------

TMP=$(mktemp -d "${TMPDIR:-/tmp}/cluttergoblin.XXXXXX")
trap 'rm -rf "$TMP"' EXIT INT TERM

fetch() { # $1 url, $2 destination
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 2 -o "$2" "$1"
  elif command -v wget >/dev/null 2>&1; then
    wget -q -O "$2" "$1"
  else
    die "need curl or wget to download"
  fi
}

step "downloading $SLUG@$REVISION"
FETCHED=""
if fetch "https://codeload.github.com/$SLUG/tar.gz/$REVISION" "$TMP/repo.tar.gz" 2>/dev/null; then
  mkdir -p "$TMP/src"
  if tar -xzf "$TMP/repo.tar.gz" -C "$TMP/src" 2>/dev/null; then
    FETCHED=$(find "$TMP/src" -name goblin.py -type f | head -n 1)
  fi
fi
if [ -z "$FETCHED" ]; then
  info "tarball route failed, trying the file on its own"
  fetch "https://raw.githubusercontent.com/$SLUG/$REVISION/goblin.py" "$TMP/goblin.py" \
    || die "could not download $SLUG at \"$REVISION\" (wrong ref, or no network)"
  FETCHED="$TMP/goblin.py"
fi
info "$(wc -l <"$FETCHED" | tr -d ' ') lines from $SLUG"

# ---------- 3. install ----------

step "installing"
mkdir -p "$HOME_DIR" "$BIN_DIR"
cp "$FETCHED" "$HOME_DIR/goblin.py"
[ -f "$TMP/src"/*/README.md ] && cp "$TMP/src"/*/README.md "$HOME_DIR/README.md" 2>/dev/null || true

cat >"$TOOL" <<EOF
#!/bin/sh
# generated by cluttergoblin's install.sh
exec "$PYTHON" "$HOME_DIR/goblin.py" "\$@"
EOF
chmod +x "$TOOL"
info "$HOME_DIR/goblin.py"
info "$TOOL"

# ---------- 4. prove it runs, on a scratch folder ----------

step "checking it actually works"
SMOKE="$TMP/smoke"
mkdir -p "$SMOKE"
: >"$SMOKE/invoice.pdf"
: >"$SMOKE/.hidden"
OUT=$("$TOOL" "$SMOKE" 2>&1) || die "the installed command did not run"
printf '%s\n' "$OUT" | grep -q 'invoice.pdf' || die "installed command printed no plan"
[ -f "$SMOKE/invoice.pdf" ] || die "dry run moved a file, that is a bug, stop"
info "dry run printed a plan and moved nothing"

# ---------- 5. the PATH bit people trip on ----------

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *)
    printf '\n  %s is not on your PATH yet. add this to your shell rc:\n\n' "$BIN_DIR"
    printf '    export PATH="%s:$PATH"\n' "$BIN_DIR"
    ;;
esac

printf '\n  done. try it:\n\n'
printf '    cluttergoblin ~/Downloads           # dry run, moves nothing\n'
printf '    cluttergoblin ~/Downloads --apply   # for real\n\n'