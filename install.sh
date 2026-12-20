#!/usr/bin/env bash
set -euo pipefail

REPO_URL="https://github.com/ahmadjamilofficial/imos.git"
INSTALL_DIR="${IMOS_INSTALL_DIR:-$HOME/imos}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

O=

step() { printf "${O}[%s]${X} %s\n" "$1" "$2"; }
ok() { printf "${G}      OK${X} %s\n" "${1:+- $1}"; }
fail() { printf "${R}[!] %s${X}\n" "$1" >&2; exit 1; }
spinner() {
  local pid="$1" label="$2" start="$SECONDS" i=0
  local frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
  while kill -0 "$pid" >/dev/null 2>&1; do
    local frame="${frames:i%10:1}"
    local elapsed=$((SECONDS-start))
    printf '\r%s%s%s  %s%s  %s%02ds%s' "$W" "$frame" "$X" "$O" "$label" "$D" "$elapsed" "$X"
    i=$((i+1))
    sleep 0.09
  done
  printf '\r\033[K'
}
progress() {
  local label="$1"
  shift
  "$@" >/dev/null 2>&1 &
  local pid=$!
  spinner "$pid" "$label"
  wait "$pid" || fail "$label failed"
  printf '%s✓%s  %s\n' "$O" "$X" "$label"
}
echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS Installer${X}"
echo -e "${D}    One command, one runtime, one setup flow${X}"
echo -e "${D}    Guided install with loader and staged verification${X}"
echo -e "${O}  ========================================================${X}"
echo ""

echo -e "${W}  IMOS  ·  INSTALLER${X}"
echo -e "${D}  Guided installation · staged verification${X}"
echo ""
step "1/9" "Resolving repository source"
if [[ -f "$SCRIPT_DIR/setup.py" && -d "$SCRIPT_DIR/imos" ]]; then
  REPO_DIR="$SCRIPT_DIR"
  ok "Using current repository"
elif [[ -f "$INSTALL_DIR/setup.py" && -d "$INSTALL_DIR/imos" ]]; then
  REPO_DIR="$INSTALL_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Updating repository" git -C "$REPO_DIR" pull --ff-only
  else
    ok "Using existing installation"
  fi
else
  REPO_DIR="$INSTALL_DIR"
  rm -rf "$REPO_DIR"
  mkdir -p "$REPO_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Cloning repository" git clone "$REPO_URL" "$REPO_DIR"
  else
    command -v curl >/dev/null 2>&1 || fail "curl is required when git is unavailable"
    TMP="$(mktemp)"
    progress "Downloading repository archive" curl -fsSL "https://github.com/ahmadjamilofficial/imos/archive/refs/heads/main.tar.gz" -o "$TMP"
    progress "Extracting repository archive" tar -xzf "$TMP" --strip-components=1 -C "$REPO_DIR"
    rm -f "$TMP"
  fi
fi

step "2/9" "Checking Python runtime"
if command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
else
  fail "Python 3.10+ is required"
fi
ok "$($PY --version 2>&1)"

step "3/9" "Preparing virtual environment"
if [[ ! -d "$REPO_DIR/venv" ]]; then
  progress "Creating virtual environment" "$PY" -m venv "$REPO_DIR/venv"
else
  ok "Using existing virtual environment"
fi
VENV_PY="$REPO_DIR/venv/bin/python"
[[ -x "$VENV_PY" ]] || fail "Virtual environment is missing"

step "4/9" "Installing IMOS runtime"
progress "Upgrading pip" "$VENV_PY" -m pip install --upgrade pip
progress "Installing project dependencies" "$VENV_PY" -m pip install -r "$REPO_DIR/requirements.txt"
progress "Installing IMOS command" "$VENV_PY" -m pip install -e "$REPO_DIR"
step "5/9" "Installing Playwright browser runtime"
progress "Installing Chromium for Playwright" "$VENV_PY" -m playwright install chromium

step "6/9" "Preparing local configuration"
if [[ ! -f "$REPO_DIR/.env" ]]; then
  if [[ -f "$REPO_DIR/.env.example" ]]; then
    cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
    ok "Created .env from template"
  else
    touch "$REPO_DIR/.env"
    ok "Created empty .env"
  fi
else
  ok "Existing .env preserved"
fi
progress "Bootstrapping IMOS home, providers, and services" "$VENV_PY" -c "
from pathlib import Path
from setup.bootstrap import initialize_imos_runtime, print_bootstrap_summary
s = initialize_imos_runtime(Path('$REPO_DIR'))
print_bootstrap_summary(s)
"

step "7/9" "Installing global launcher"
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/imos" <<EOF
#!/usr/bin/env bash
exec "$VENV_PY" -m imos.cli "\$@"
EOF
chmod +x "$BIN_DIR/imos"
ok "Installed launcher at $BIN_DIR/imos"

case ":$PATH:" in
  *":$BIN_DIR:"*) ok "Launcher directory already on PATH" ;;
  *)
    echo ""
    echo -e "${O}  Add this to your shell profile:${X}"
    echo -e "  ${W}export PATH=\"\$HOME/.local/bin:\$PATH\"${X}"
    echo ""
    ;;
esac

step "8/9" "Running guided setup checks"
progress "Installing editor bridge config" "$VENV_PY" -m imos.cli mcp install
progress "Installing wake listener" "$VENV_PY" -m imos.cli wake install
progress "Checking runtime status" "$VENV_PY" -m imos.cli status

step "9/9" "Optional first-time wizard"
if [[ -t 0 ]]; then
  read -r -p "Run IMOS setup wizard (models, services, integrations)? [Y/n]: " RUN_WIZARD
  if [[ ! "$RUN_WIZARD" =~ ^[Nn]$ ]]; then
    "$VENV_PY" -c "
from pathlib import Path
from setup.wizard import run_setup_wizard
run_setup_wizard(Path('$REPO_DIR'), Path('$REPO_DIR'), forced=True)
" || true
  fi
else
  ok "Non-interactive install — run: imos  then  /model add  or  python -m setup.wizard"
fi

echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS is installed${X}"
echo -e "${O}  ========================================================${X}"
echo ""
echo -e "  Start IMOS:              ${W}imos${X}"
echo -e "  Dashboard:               ${W}http://127.0.0.1:7070${X}  or  ${W}imos dashboard${X}"
echo -e "  All services:            ${W}imos${X}  →  ${W}/services${X}"
echo -e "  Add any model:           ${W}/model add <type> <model-id> [key] [base_url]${X}"
echo -e "  Provider types:          ${W}/model types${X}"
echo -e "  Re-run setup wizard:     ${W}python -m setup.wizard${X}  (from repo)"
echo -e "  Repository:              ${D}$REPO_URL${X}"
echo ""
\033[38;5;208m'; W=

step() { printf "${O}[%s]${X} %s\n" "$1" "$2"; }
ok() { printf "${G}      OK${X} %s\n" "${1:+- $1}"; }
fail() { printf "${R}[!] %s${X}\n" "$1" >&2; exit 1; }
spinner() {
  local pid="$1" label="$2" start="$SECONDS" i=0
  local frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
  while kill -0 "$pid" >/dev/null 2>&1; do
    local frame="${frames:i%10:1}"
    local elapsed=$((SECONDS-start))
    printf '\r%s  %s%s  %s%s  %s%02ds%s' "$W" "$frame" "$X" "$O" "$label" "$D" "$elapsed" "$X"
    i=$((i+1))
    sleep 0.09
  done
  printf '\r\\033[K'
}
progress() {
  local label="$1"
  shift
  "$@" >/dev/null 2>&1 &
  local pid=$!
  spinner "$pid" "$label"
  wait "$pid" || fail "$label failed"
  printf '%s  ✓  %s%s\\n' "$O" "$label" "$X"
}
echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS Installer${X}"
echo -e "${D}    One command, one runtime, one setup flow${X}"
echo -e "${D}    Guided install with loader and staged verification${X}"
echo -e "${O}  ========================================================${X}"
echo ""

echo -e "${W}  IMOS  ·  INSTALLER${X}"
echo -e "${D}  Guided installation · staged verification${X}"
echo ""
step "1/9" "Resolving repository source"
if [[ -f "$SCRIPT_DIR/setup.py" && -d "$SCRIPT_DIR/imos" ]]; then
  REPO_DIR="$SCRIPT_DIR"
  ok "Using current repository"
elif [[ -f "$INSTALL_DIR/setup.py" && -d "$INSTALL_DIR/imos" ]]; then
  REPO_DIR="$INSTALL_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Updating repository" git -C "$REPO_DIR" pull --ff-only
  else
    ok "Using existing installation"
  fi
else
  REPO_DIR="$INSTALL_DIR"
  rm -rf "$REPO_DIR"
  mkdir -p "$REPO_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Cloning repository" git clone "$REPO_URL" "$REPO_DIR"
  else
    command -v curl >/dev/null 2>&1 || fail "curl is required when git is unavailable"
    TMP="$(mktemp)"
    progress "Downloading repository archive" curl -fsSL "https://github.com/ahmadjamilofficial/imos/archive/refs/heads/main.tar.gz" -o "$TMP"
    progress "Extracting repository archive" tar -xzf "$TMP" --strip-components=1 -C "$REPO_DIR"
    rm -f "$TMP"
  fi
fi

step "2/9" "Checking Python runtime"
if command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
else
  fail "Python 3.10+ is required"
fi
ok "$($PY --version 2>&1)"

step "3/9" "Preparing virtual environment"
if [[ ! -d "$REPO_DIR/venv" ]]; then
  progress "Creating virtual environment" "$PY" -m venv "$REPO_DIR/venv"
else
  ok "Using existing virtual environment"
fi
VENV_PY="$REPO_DIR/venv/bin/python"
[[ -x "$VENV_PY" ]] || fail "Virtual environment is missing"

step "4/9" "Installing IMOS runtime"
progress "Upgrading pip" "$VENV_PY" -m pip install --upgrade pip
progress "Installing project dependencies" "$VENV_PY" -m pip install -r "$REPO_DIR/requirements.txt"
progress "Installing IMOS command" "$VENV_PY" -m pip install -e "$REPO_DIR"
step "5/9" "Installing Playwright browser runtime"
progress "Installing Chromium for Playwright" "$VENV_PY" -m playwright install chromium

step "6/9" "Preparing local configuration"
if [[ ! -f "$REPO_DIR/.env" ]]; then
  if [[ -f "$REPO_DIR/.env.example" ]]; then
    cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
    ok "Created .env from template"
  else
    touch "$REPO_DIR/.env"
    ok "Created empty .env"
  fi
else
  ok "Existing .env preserved"
fi
progress "Bootstrapping IMOS home, providers, and services" "$VENV_PY" -c "
from pathlib import Path
from setup.bootstrap import initialize_imos_runtime, print_bootstrap_summary
s = initialize_imos_runtime(Path('$REPO_DIR'))
print_bootstrap_summary(s)
"

step "7/9" "Installing global launcher"
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/imos" <<EOF
#!/usr/bin/env bash
exec "$VENV_PY" -m imos.cli "\$@"
EOF
chmod +x "$BIN_DIR/imos"
ok "Installed launcher at $BIN_DIR/imos"

case ":$PATH:" in
  *":$BIN_DIR:"*) ok "Launcher directory already on PATH" ;;
  *)
    echo ""
    echo -e "${O}  Add this to your shell profile:${X}"
    echo -e "  ${W}export PATH=\"\$HOME/.local/bin:\$PATH\"${X}"
    echo ""
    ;;
esac

step "8/9" "Running guided setup checks"
progress "Installing editor bridge config" "$VENV_PY" -m imos.cli mcp install
progress "Installing wake listener" "$VENV_PY" -m imos.cli wake install
progress "Checking runtime status" "$VENV_PY" -m imos.cli status

step "9/9" "Optional first-time wizard"
if [[ -t 0 ]]; then
  read -r -p "Run IMOS setup wizard (models, services, integrations)? [Y/n]: " RUN_WIZARD
  if [[ ! "$RUN_WIZARD" =~ ^[Nn]$ ]]; then
    "$VENV_PY" -c "
from pathlib import Path
from setup.wizard import run_setup_wizard
run_setup_wizard(Path('$REPO_DIR'), Path('$REPO_DIR'), forced=True)
" || true
  fi
else
  ok "Non-interactive install — run: imos  then  /model add  or  python -m setup.wizard"
fi

echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS is installed${X}"
echo -e "${O}  ========================================================${X}"
echo ""
echo -e "  Start IMOS:              ${W}imos${X}"
echo -e "  Dashboard:               ${W}http://127.0.0.1:7070${X}  or  ${W}imos dashboard${X}"
echo -e "  All services:            ${W}imos${X}  →  ${W}/services${X}"
echo -e "  Add any model:           ${W}/model add <type> <model-id> [key] [base_url]${X}"
echo -e "  Provider types:          ${W}/model types${X}"
echo -e "  Re-run setup wizard:     ${W}python -m setup.wizard${X}  (from repo)"
echo -e "  Repository:              ${D}$REPO_URL${X}"
echo ""
\033[1;37m'; G=

step() { printf "${O}[%s]${X} %s\n" "$1" "$2"; }
ok() { printf "${G}      OK${X} %s\n" "${1:+- $1}"; }
fail() { printf "${R}[!] %s${X}\n" "$1" >&2; exit 1; }
spinner() {
  local pid="$1" label="$2" start="$SECONDS" i=0
  local frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
  while kill -0 "$pid" >/dev/null 2>&1; do
    local frame="${frames:i%10:1}"
    local elapsed=$((SECONDS-start))
    printf '\r%s  %s%s  %s%s  %s%02ds%s' "$W" "$frame" "$X" "$O" "$label" "$D" "$elapsed" "$X"
    i=$((i+1))
    sleep 0.09
  done
  printf '\r\\033[K'
}
progress() {
  local label="$1"
  shift
  "$@" >/dev/null 2>&1 &
  local pid=$!
  spinner "$pid" "$label"
  wait "$pid" || fail "$label failed"
  printf '%s  ✓  %s%s\\n' "$O" "$label" "$X"
}
echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS Installer${X}"
echo -e "${D}    One command, one runtime, one setup flow${X}"
echo -e "${D}    Guided install with loader and staged verification${X}"
echo -e "${O}  ========================================================${X}"
echo ""

echo -e "${W}  IMOS  ·  INSTALLER${X}"
echo -e "${D}  Guided installation · staged verification${X}"
echo ""
step "1/9" "Resolving repository source"
if [[ -f "$SCRIPT_DIR/setup.py" && -d "$SCRIPT_DIR/imos" ]]; then
  REPO_DIR="$SCRIPT_DIR"
  ok "Using current repository"
elif [[ -f "$INSTALL_DIR/setup.py" && -d "$INSTALL_DIR/imos" ]]; then
  REPO_DIR="$INSTALL_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Updating repository" git -C "$REPO_DIR" pull --ff-only
  else
    ok "Using existing installation"
  fi
else
  REPO_DIR="$INSTALL_DIR"
  rm -rf "$REPO_DIR"
  mkdir -p "$REPO_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Cloning repository" git clone "$REPO_URL" "$REPO_DIR"
  else
    command -v curl >/dev/null 2>&1 || fail "curl is required when git is unavailable"
    TMP="$(mktemp)"
    progress "Downloading repository archive" curl -fsSL "https://github.com/ahmadjamilofficial/imos/archive/refs/heads/main.tar.gz" -o "$TMP"
    progress "Extracting repository archive" tar -xzf "$TMP" --strip-components=1 -C "$REPO_DIR"
    rm -f "$TMP"
  fi
fi

step "2/9" "Checking Python runtime"
if command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
else
  fail "Python 3.10+ is required"
fi
ok "$($PY --version 2>&1)"

step "3/9" "Preparing virtual environment"
if [[ ! -d "$REPO_DIR/venv" ]]; then
  progress "Creating virtual environment" "$PY" -m venv "$REPO_DIR/venv"
else
  ok "Using existing virtual environment"
fi
VENV_PY="$REPO_DIR/venv/bin/python"
[[ -x "$VENV_PY" ]] || fail "Virtual environment is missing"

step "4/9" "Installing IMOS runtime"
progress "Upgrading pip" "$VENV_PY" -m pip install --upgrade pip
progress "Installing project dependencies" "$VENV_PY" -m pip install -r "$REPO_DIR/requirements.txt"
progress "Installing IMOS command" "$VENV_PY" -m pip install -e "$REPO_DIR"
step "5/9" "Installing Playwright browser runtime"
progress "Installing Chromium for Playwright" "$VENV_PY" -m playwright install chromium

step "6/9" "Preparing local configuration"
if [[ ! -f "$REPO_DIR/.env" ]]; then
  if [[ -f "$REPO_DIR/.env.example" ]]; then
    cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
    ok "Created .env from template"
  else
    touch "$REPO_DIR/.env"
    ok "Created empty .env"
  fi
else
  ok "Existing .env preserved"
fi
progress "Bootstrapping IMOS home, providers, and services" "$VENV_PY" -c "
from pathlib import Path
from setup.bootstrap import initialize_imos_runtime, print_bootstrap_summary
s = initialize_imos_runtime(Path('$REPO_DIR'))
print_bootstrap_summary(s)
"

step "7/9" "Installing global launcher"
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/imos" <<EOF
#!/usr/bin/env bash
exec "$VENV_PY" -m imos.cli "\$@"
EOF
chmod +x "$BIN_DIR/imos"
ok "Installed launcher at $BIN_DIR/imos"

case ":$PATH:" in
  *":$BIN_DIR:"*) ok "Launcher directory already on PATH" ;;
  *)
    echo ""
    echo -e "${O}  Add this to your shell profile:${X}"
    echo -e "  ${W}export PATH=\"\$HOME/.local/bin:\$PATH\"${X}"
    echo ""
    ;;
esac

step "8/9" "Running guided setup checks"
progress "Installing editor bridge config" "$VENV_PY" -m imos.cli mcp install
progress "Installing wake listener" "$VENV_PY" -m imos.cli wake install
progress "Checking runtime status" "$VENV_PY" -m imos.cli status

step "9/9" "Optional first-time wizard"
if [[ -t 0 ]]; then
  read -r -p "Run IMOS setup wizard (models, services, integrations)? [Y/n]: " RUN_WIZARD
  if [[ ! "$RUN_WIZARD" =~ ^[Nn]$ ]]; then
    "$VENV_PY" -c "
from pathlib import Path
from setup.wizard import run_setup_wizard
run_setup_wizard(Path('$REPO_DIR'), Path('$REPO_DIR'), forced=True)
" || true
  fi
else
  ok "Non-interactive install — run: imos  then  /model add  or  python -m setup.wizard"
fi

echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS is installed${X}"
echo -e "${O}  ========================================================${X}"
echo ""
echo -e "  Start IMOS:              ${W}imos${X}"
echo -e "  Dashboard:               ${W}http://127.0.0.1:7070${X}  or  ${W}imos dashboard${X}"
echo -e "  All services:            ${W}imos${X}  →  ${W}/services${X}"
echo -e "  Add any model:           ${W}/model add <type> <model-id> [key] [base_url]${X}"
echo -e "  Provider types:          ${W}/model types${X}"
echo -e "  Re-run setup wizard:     ${W}python -m setup.wizard${X}  (from repo)"
echo -e "  Repository:              ${D}$REPO_URL${X}"
echo ""
\033[38;5;208m'; R=

step() { printf "${O}[%s]${X} %s\n" "$1" "$2"; }
ok() { printf "${G}      OK${X} %s\n" "${1:+- $1}"; }
fail() { printf "${R}[!] %s${X}\n" "$1" >&2; exit 1; }
spinner() {
  local pid="$1" label="$2" start="$SECONDS" i=0
  local frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
  while kill -0 "$pid" >/dev/null 2>&1; do
    local frame="${frames:i%10:1}"
    local elapsed=$((SECONDS-start))
    printf '\r%s  %s%s  %s%s  %s%02ds%s' "$W" "$frame" "$X" "$O" "$label" "$D" "$elapsed" "$X"
    i=$((i+1))
    sleep 0.09
  done
  printf '\r\\033[K'
}
progress() {
  local label="$1"
  shift
  "$@" >/dev/null 2>&1 &
  local pid=$!
  spinner "$pid" "$label"
  wait "$pid" || fail "$label failed"
  printf '%s  ✓  %s%s\\n' "$O" "$label" "$X"
}
echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS Installer${X}"
echo -e "${D}    One command, one runtime, one setup flow${X}"
echo -e "${D}    Guided install with loader and staged verification${X}"
echo -e "${O}  ========================================================${X}"
echo ""

echo -e "${W}  IMOS  ·  INSTALLER${X}"
echo -e "${D}  Guided installation · staged verification${X}"
echo ""
step "1/9" "Resolving repository source"
if [[ -f "$SCRIPT_DIR/setup.py" && -d "$SCRIPT_DIR/imos" ]]; then
  REPO_DIR="$SCRIPT_DIR"
  ok "Using current repository"
elif [[ -f "$INSTALL_DIR/setup.py" && -d "$INSTALL_DIR/imos" ]]; then
  REPO_DIR="$INSTALL_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Updating repository" git -C "$REPO_DIR" pull --ff-only
  else
    ok "Using existing installation"
  fi
else
  REPO_DIR="$INSTALL_DIR"
  rm -rf "$REPO_DIR"
  mkdir -p "$REPO_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Cloning repository" git clone "$REPO_URL" "$REPO_DIR"
  else
    command -v curl >/dev/null 2>&1 || fail "curl is required when git is unavailable"
    TMP="$(mktemp)"
    progress "Downloading repository archive" curl -fsSL "https://github.com/ahmadjamilofficial/imos/archive/refs/heads/main.tar.gz" -o "$TMP"
    progress "Extracting repository archive" tar -xzf "$TMP" --strip-components=1 -C "$REPO_DIR"
    rm -f "$TMP"
  fi
fi

step "2/9" "Checking Python runtime"
if command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
else
  fail "Python 3.10+ is required"
fi
ok "$($PY --version 2>&1)"

step "3/9" "Preparing virtual environment"
if [[ ! -d "$REPO_DIR/venv" ]]; then
  progress "Creating virtual environment" "$PY" -m venv "$REPO_DIR/venv"
else
  ok "Using existing virtual environment"
fi
VENV_PY="$REPO_DIR/venv/bin/python"
[[ -x "$VENV_PY" ]] || fail "Virtual environment is missing"

step "4/9" "Installing IMOS runtime"
progress "Upgrading pip" "$VENV_PY" -m pip install --upgrade pip
progress "Installing project dependencies" "$VENV_PY" -m pip install -r "$REPO_DIR/requirements.txt"
progress "Installing IMOS command" "$VENV_PY" -m pip install -e "$REPO_DIR"
step "5/9" "Installing Playwright browser runtime"
progress "Installing Chromium for Playwright" "$VENV_PY" -m playwright install chromium

step "6/9" "Preparing local configuration"
if [[ ! -f "$REPO_DIR/.env" ]]; then
  if [[ -f "$REPO_DIR/.env.example" ]]; then
    cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
    ok "Created .env from template"
  else
    touch "$REPO_DIR/.env"
    ok "Created empty .env"
  fi
else
  ok "Existing .env preserved"
fi
progress "Bootstrapping IMOS home, providers, and services" "$VENV_PY" -c "
from pathlib import Path
from setup.bootstrap import initialize_imos_runtime, print_bootstrap_summary
s = initialize_imos_runtime(Path('$REPO_DIR'))
print_bootstrap_summary(s)
"

step "7/9" "Installing global launcher"
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/imos" <<EOF
#!/usr/bin/env bash
exec "$VENV_PY" -m imos.cli "\$@"
EOF
chmod +x "$BIN_DIR/imos"
ok "Installed launcher at $BIN_DIR/imos"

case ":$PATH:" in
  *":$BIN_DIR:"*) ok "Launcher directory already on PATH" ;;
  *)
    echo ""
    echo -e "${O}  Add this to your shell profile:${X}"
    echo -e "  ${W}export PATH=\"\$HOME/.local/bin:\$PATH\"${X}"
    echo ""
    ;;
esac

step "8/9" "Running guided setup checks"
progress "Installing editor bridge config" "$VENV_PY" -m imos.cli mcp install
progress "Installing wake listener" "$VENV_PY" -m imos.cli wake install
progress "Checking runtime status" "$VENV_PY" -m imos.cli status

step "9/9" "Optional first-time wizard"
if [[ -t 0 ]]; then
  read -r -p "Run IMOS setup wizard (models, services, integrations)? [Y/n]: " RUN_WIZARD
  if [[ ! "$RUN_WIZARD" =~ ^[Nn]$ ]]; then
    "$VENV_PY" -c "
from pathlib import Path
from setup.wizard import run_setup_wizard
run_setup_wizard(Path('$REPO_DIR'), Path('$REPO_DIR'), forced=True)
" || true
  fi
else
  ok "Non-interactive install — run: imos  then  /model add  or  python -m setup.wizard"
fi

echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS is installed${X}"
echo -e "${O}  ========================================================${X}"
echo ""
echo -e "  Start IMOS:              ${W}imos${X}"
echo -e "  Dashboard:               ${W}http://127.0.0.1:7070${X}  or  ${W}imos dashboard${X}"
echo -e "  All services:            ${W}imos${X}  →  ${W}/services${X}"
echo -e "  Add any model:           ${W}/model add <type> <model-id> [key] [base_url]${X}"
echo -e "  Provider types:          ${W}/model types${X}"
echo -e "  Re-run setup wizard:     ${W}python -m setup.wizard${X}  (from repo)"
echo -e "  Repository:              ${D}$REPO_URL${X}"
echo ""
\033[38;5;208m'; D=

step() { printf "${O}[%s]${X} %s\n" "$1" "$2"; }
ok() { printf "${G}      OK${X} %s\n" "${1:+- $1}"; }
fail() { printf "${R}[!] %s${X}\n" "$1" >&2; exit 1; }
spinner() {
  local pid="$1" label="$2" start="$SECONDS" i=0
  local frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
  while kill -0 "$pid" >/dev/null 2>&1; do
    local frame="${frames:i%10:1}"
    local elapsed=$((SECONDS-start))
    printf '\r%s  %s%s  %s%s  %s%02ds%s' "$W" "$frame" "$X" "$O" "$label" "$D" "$elapsed" "$X"
    i=$((i+1))
    sleep 0.09
  done
  printf '\r\\033[K'
}
progress() {
  local label="$1"
  shift
  "$@" >/dev/null 2>&1 &
  local pid=$!
  spinner "$pid" "$label"
  wait "$pid" || fail "$label failed"
  printf '%s  ✓  %s%s\\n' "$O" "$label" "$X"
}
echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS Installer${X}"
echo -e "${D}    One command, one runtime, one setup flow${X}"
echo -e "${D}    Guided install with loader and staged verification${X}"
echo -e "${O}  ========================================================${X}"
echo ""

echo -e "${W}  IMOS  ·  INSTALLER${X}"
echo -e "${D}  Guided installation · staged verification${X}"
echo ""
step "1/9" "Resolving repository source"
if [[ -f "$SCRIPT_DIR/setup.py" && -d "$SCRIPT_DIR/imos" ]]; then
  REPO_DIR="$SCRIPT_DIR"
  ok "Using current repository"
elif [[ -f "$INSTALL_DIR/setup.py" && -d "$INSTALL_DIR/imos" ]]; then
  REPO_DIR="$INSTALL_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Updating repository" git -C "$REPO_DIR" pull --ff-only
  else
    ok "Using existing installation"
  fi
else
  REPO_DIR="$INSTALL_DIR"
  rm -rf "$REPO_DIR"
  mkdir -p "$REPO_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Cloning repository" git clone "$REPO_URL" "$REPO_DIR"
  else
    command -v curl >/dev/null 2>&1 || fail "curl is required when git is unavailable"
    TMP="$(mktemp)"
    progress "Downloading repository archive" curl -fsSL "https://github.com/ahmadjamilofficial/imos/archive/refs/heads/main.tar.gz" -o "$TMP"
    progress "Extracting repository archive" tar -xzf "$TMP" --strip-components=1 -C "$REPO_DIR"
    rm -f "$TMP"
  fi
fi

step "2/9" "Checking Python runtime"
if command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
else
  fail "Python 3.10+ is required"
fi
ok "$($PY --version 2>&1)"

step "3/9" "Preparing virtual environment"
if [[ ! -d "$REPO_DIR/venv" ]]; then
  progress "Creating virtual environment" "$PY" -m venv "$REPO_DIR/venv"
else
  ok "Using existing virtual environment"
fi
VENV_PY="$REPO_DIR/venv/bin/python"
[[ -x "$VENV_PY" ]] || fail "Virtual environment is missing"

step "4/9" "Installing IMOS runtime"
progress "Upgrading pip" "$VENV_PY" -m pip install --upgrade pip
progress "Installing project dependencies" "$VENV_PY" -m pip install -r "$REPO_DIR/requirements.txt"
progress "Installing IMOS command" "$VENV_PY" -m pip install -e "$REPO_DIR"
step "5/9" "Installing Playwright browser runtime"
progress "Installing Chromium for Playwright" "$VENV_PY" -m playwright install chromium

step "6/9" "Preparing local configuration"
if [[ ! -f "$REPO_DIR/.env" ]]; then
  if [[ -f "$REPO_DIR/.env.example" ]]; then
    cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
    ok "Created .env from template"
  else
    touch "$REPO_DIR/.env"
    ok "Created empty .env"
  fi
else
  ok "Existing .env preserved"
fi
progress "Bootstrapping IMOS home, providers, and services" "$VENV_PY" -c "
from pathlib import Path
from setup.bootstrap import initialize_imos_runtime, print_bootstrap_summary
s = initialize_imos_runtime(Path('$REPO_DIR'))
print_bootstrap_summary(s)
"

step "7/9" "Installing global launcher"
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/imos" <<EOF
#!/usr/bin/env bash
exec "$VENV_PY" -m imos.cli "\$@"
EOF
chmod +x "$BIN_DIR/imos"
ok "Installed launcher at $BIN_DIR/imos"

case ":$PATH:" in
  *":$BIN_DIR:"*) ok "Launcher directory already on PATH" ;;
  *)
    echo ""
    echo -e "${O}  Add this to your shell profile:${X}"
    echo -e "  ${W}export PATH=\"\$HOME/.local/bin:\$PATH\"${X}"
    echo ""
    ;;
esac

step "8/9" "Running guided setup checks"
progress "Installing editor bridge config" "$VENV_PY" -m imos.cli mcp install
progress "Installing wake listener" "$VENV_PY" -m imos.cli wake install
progress "Checking runtime status" "$VENV_PY" -m imos.cli status

step "9/9" "Optional first-time wizard"
if [[ -t 0 ]]; then
  read -r -p "Run IMOS setup wizard (models, services, integrations)? [Y/n]: " RUN_WIZARD
  if [[ ! "$RUN_WIZARD" =~ ^[Nn]$ ]]; then
    "$VENV_PY" -c "
from pathlib import Path
from setup.wizard import run_setup_wizard
run_setup_wizard(Path('$REPO_DIR'), Path('$REPO_DIR'), forced=True)
" || true
  fi
else
  ok "Non-interactive install — run: imos  then  /model add  or  python -m setup.wizard"
fi

echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS is installed${X}"
echo -e "${O}  ========================================================${X}"
echo ""
echo -e "  Start IMOS:              ${W}imos${X}"
echo -e "  Dashboard:               ${W}http://127.0.0.1:7070${X}  or  ${W}imos dashboard${X}"
echo -e "  All services:            ${W}imos${X}  →  ${W}/services${X}"
echo -e "  Add any model:           ${W}/model add <type> <model-id> [key] [base_url]${X}"
echo -e "  Provider types:          ${W}/model types${X}"
echo -e "  Re-run setup wizard:     ${W}python -m setup.wizard${X}  (from repo)"
echo -e "  Repository:              ${D}$REPO_URL${X}"
echo ""
\033[2m'; X=

step() { printf "${O}[%s]${X} %s\n" "$1" "$2"; }
ok() { printf "${G}      OK${X} %s\n" "${1:+- $1}"; }
fail() { printf "${R}[!] %s${X}\n" "$1" >&2; exit 1; }
spinner() {
  local pid="$1" label="$2" start="$SECONDS" i=0
  local frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
  while kill -0 "$pid" >/dev/null 2>&1; do
    local frame="${frames:i%10:1}"
    local elapsed=$((SECONDS-start))
    printf '\r%s  %s%s  %s%s  %s%02ds%s' "$W" "$frame" "$X" "$O" "$label" "$D" "$elapsed" "$X"
    i=$((i+1))
    sleep 0.09
  done
  printf '\r\\033[K'
}
progress() {
  local label="$1"
  shift
  "$@" >/dev/null 2>&1 &
  local pid=$!
  spinner "$pid" "$label"
  wait "$pid" || fail "$label failed"
  printf '%s  ✓  %s%s\\n' "$O" "$label" "$X"
}
echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS Installer${X}"
echo -e "${D}    One command, one runtime, one setup flow${X}"
echo -e "${D}    Guided install with loader and staged verification${X}"
echo -e "${O}  ========================================================${X}"
echo ""

echo -e "${W}  IMOS  ·  INSTALLER${X}"
echo -e "${D}  Guided installation · staged verification${X}"
echo ""
step "1/9" "Resolving repository source"
if [[ -f "$SCRIPT_DIR/setup.py" && -d "$SCRIPT_DIR/imos" ]]; then
  REPO_DIR="$SCRIPT_DIR"
  ok "Using current repository"
elif [[ -f "$INSTALL_DIR/setup.py" && -d "$INSTALL_DIR/imos" ]]; then
  REPO_DIR="$INSTALL_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Updating repository" git -C "$REPO_DIR" pull --ff-only
  else
    ok "Using existing installation"
  fi
else
  REPO_DIR="$INSTALL_DIR"
  rm -rf "$REPO_DIR"
  mkdir -p "$REPO_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Cloning repository" git clone "$REPO_URL" "$REPO_DIR"
  else
    command -v curl >/dev/null 2>&1 || fail "curl is required when git is unavailable"
    TMP="$(mktemp)"
    progress "Downloading repository archive" curl -fsSL "https://github.com/ahmadjamilofficial/imos/archive/refs/heads/main.tar.gz" -o "$TMP"
    progress "Extracting repository archive" tar -xzf "$TMP" --strip-components=1 -C "$REPO_DIR"
    rm -f "$TMP"
  fi
fi

step "2/9" "Checking Python runtime"
if command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
else
  fail "Python 3.10+ is required"
fi
ok "$($PY --version 2>&1)"

step "3/9" "Preparing virtual environment"
if [[ ! -d "$REPO_DIR/venv" ]]; then
  progress "Creating virtual environment" "$PY" -m venv "$REPO_DIR/venv"
else
  ok "Using existing virtual environment"
fi
VENV_PY="$REPO_DIR/venv/bin/python"
[[ -x "$VENV_PY" ]] || fail "Virtual environment is missing"

step "4/9" "Installing IMOS runtime"
progress "Upgrading pip" "$VENV_PY" -m pip install --upgrade pip
progress "Installing project dependencies" "$VENV_PY" -m pip install -r "$REPO_DIR/requirements.txt"
progress "Installing IMOS command" "$VENV_PY" -m pip install -e "$REPO_DIR"
step "5/9" "Installing Playwright browser runtime"
progress "Installing Chromium for Playwright" "$VENV_PY" -m playwright install chromium

step "6/9" "Preparing local configuration"
if [[ ! -f "$REPO_DIR/.env" ]]; then
  if [[ -f "$REPO_DIR/.env.example" ]]; then
    cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
    ok "Created .env from template"
  else
    touch "$REPO_DIR/.env"
    ok "Created empty .env"
  fi
else
  ok "Existing .env preserved"
fi
progress "Bootstrapping IMOS home, providers, and services" "$VENV_PY" -c "
from pathlib import Path
from setup.bootstrap import initialize_imos_runtime, print_bootstrap_summary
s = initialize_imos_runtime(Path('$REPO_DIR'))
print_bootstrap_summary(s)
"

step "7/9" "Installing global launcher"
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/imos" <<EOF
#!/usr/bin/env bash
exec "$VENV_PY" -m imos.cli "\$@"
EOF
chmod +x "$BIN_DIR/imos"
ok "Installed launcher at $BIN_DIR/imos"

case ":$PATH:" in
  *":$BIN_DIR:"*) ok "Launcher directory already on PATH" ;;
  *)
    echo ""
    echo -e "${O}  Add this to your shell profile:${X}"
    echo -e "  ${W}export PATH=\"\$HOME/.local/bin:\$PATH\"${X}"
    echo ""
    ;;
esac

step "8/9" "Running guided setup checks"
progress "Installing editor bridge config" "$VENV_PY" -m imos.cli mcp install
progress "Installing wake listener" "$VENV_PY" -m imos.cli wake install
progress "Checking runtime status" "$VENV_PY" -m imos.cli status

step "9/9" "Optional first-time wizard"
if [[ -t 0 ]]; then
  read -r -p "Run IMOS setup wizard (models, services, integrations)? [Y/n]: " RUN_WIZARD
  if [[ ! "$RUN_WIZARD" =~ ^[Nn]$ ]]; then
    "$VENV_PY" -c "
from pathlib import Path
from setup.wizard import run_setup_wizard
run_setup_wizard(Path('$REPO_DIR'), Path('$REPO_DIR'), forced=True)
" || true
  fi
else
  ok "Non-interactive install — run: imos  then  /model add  or  python -m setup.wizard"
fi

echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS is installed${X}"
echo -e "${O}  ========================================================${X}"
echo ""
echo -e "  Start IMOS:              ${W}imos${X}"
echo -e "  Dashboard:               ${W}http://127.0.0.1:7070${X}  or  ${W}imos dashboard${X}"
echo -e "  All services:            ${W}imos${X}  →  ${W}/services${X}"
echo -e "  Add any model:           ${W}/model add <type> <model-id> [key] [base_url]${X}"
echo -e "  Provider types:          ${W}/model types${X}"
echo -e "  Re-run setup wizard:     ${W}python -m setup.wizard${X}  (from repo)"
echo -e "  Repository:              ${D}$REPO_URL${X}"
echo ""
\033[0m'

step() { printf "${O}[%s]${X} %s\n" "$1" "$2"; }
ok() { printf "${G}      OK${X} %s\n" "${1:+- $1}"; }
fail() { printf "${R}[!] %s${X}\n" "$1" >&2; exit 1; }
spinner() {
  local pid="$1" label="$2" start="$SECONDS" i=0
  local frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
  while kill -0 "$pid" >/dev/null 2>&1; do
    local frame="${frames:i%10:1}"
    local elapsed=$((SECONDS-start))
    printf '\r%s  %s%s  %s%s  %s%02ds%s' "$W" "$frame" "$X" "$O" "$label" "$D" "$elapsed" "$X"
    i=$((i+1))
    sleep 0.09
  done
  printf '\r\\033[K'
}
progress() {
  local label="$1"
  shift
  "$@" >/dev/null 2>&1 &
  local pid=$!
  spinner "$pid" "$label"
  wait "$pid" || fail "$label failed"
  printf '%s  ✓  %s%s\\n' "$O" "$label" "$X"
}
echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS Installer${X}"
echo -e "${D}    One command, one runtime, one setup flow${X}"
echo -e "${D}    Guided install with loader and staged verification${X}"
echo -e "${O}  ========================================================${X}"
echo ""

echo -e "${W}  IMOS  ·  INSTALLER${X}"
echo -e "${D}  Guided installation · staged verification${X}"
echo ""
step "1/9" "Resolving repository source"
if [[ -f "$SCRIPT_DIR/setup.py" && -d "$SCRIPT_DIR/imos" ]]; then
  REPO_DIR="$SCRIPT_DIR"
  ok "Using current repository"
elif [[ -f "$INSTALL_DIR/setup.py" && -d "$INSTALL_DIR/imos" ]]; then
  REPO_DIR="$INSTALL_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Updating repository" git -C "$REPO_DIR" pull --ff-only
  else
    ok "Using existing installation"
  fi
else
  REPO_DIR="$INSTALL_DIR"
  rm -rf "$REPO_DIR"
  mkdir -p "$REPO_DIR"
  if command -v git >/dev/null 2>&1; then
    progress "Cloning repository" git clone "$REPO_URL" "$REPO_DIR"
  else
    command -v curl >/dev/null 2>&1 || fail "curl is required when git is unavailable"
    TMP="$(mktemp)"
    progress "Downloading repository archive" curl -fsSL "https://github.com/ahmadjamilofficial/imos/archive/refs/heads/main.tar.gz" -o "$TMP"
    progress "Extracting repository archive" tar -xzf "$TMP" --strip-components=1 -C "$REPO_DIR"
    rm -f "$TMP"
  fi
fi

step "2/9" "Checking Python runtime"
if command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
else
  fail "Python 3.10+ is required"
fi
ok "$($PY --version 2>&1)"

step "3/9" "Preparing virtual environment"
if [[ ! -d "$REPO_DIR/venv" ]]; then
  progress "Creating virtual environment" "$PY" -m venv "$REPO_DIR/venv"
else
  ok "Using existing virtual environment"
fi
VENV_PY="$REPO_DIR/venv/bin/python"
[[ -x "$VENV_PY" ]] || fail "Virtual environment is missing"

step "4/9" "Installing IMOS runtime"
progress "Upgrading pip" "$VENV_PY" -m pip install --upgrade pip
progress "Installing project dependencies" "$VENV_PY" -m pip install -r "$REPO_DIR/requirements.txt"
progress "Installing IMOS command" "$VENV_PY" -m pip install -e "$REPO_DIR"
step "5/9" "Installing Playwright browser runtime"
progress "Installing Chromium for Playwright" "$VENV_PY" -m playwright install chromium

step "6/9" "Preparing local configuration"
if [[ ! -f "$REPO_DIR/.env" ]]; then
  if [[ -f "$REPO_DIR/.env.example" ]]; then
    cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
    ok "Created .env from template"
  else
    touch "$REPO_DIR/.env"
    ok "Created empty .env"
  fi
else
  ok "Existing .env preserved"
fi
progress "Bootstrapping IMOS home, providers, and services" "$VENV_PY" -c "
from pathlib import Path
from setup.bootstrap import initialize_imos_runtime, print_bootstrap_summary
s = initialize_imos_runtime(Path('$REPO_DIR'))
print_bootstrap_summary(s)
"

step "7/9" "Installing global launcher"
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/imos" <<EOF
#!/usr/bin/env bash
exec "$VENV_PY" -m imos.cli "\$@"
EOF
chmod +x "$BIN_DIR/imos"
ok "Installed launcher at $BIN_DIR/imos"

case ":$PATH:" in
  *":$BIN_DIR:"*) ok "Launcher directory already on PATH" ;;
  *)
    echo ""
    echo -e "${O}  Add this to your shell profile:${X}"
    echo -e "  ${W}export PATH=\"\$HOME/.local/bin:\$PATH\"${X}"
    echo ""
    ;;
esac

step "8/9" "Running guided setup checks"
progress "Installing editor bridge config" "$VENV_PY" -m imos.cli mcp install
progress "Installing wake listener" "$VENV_PY" -m imos.cli wake install
progress "Checking runtime status" "$VENV_PY" -m imos.cli status

step "9/9" "Optional first-time wizard"
if [[ -t 0 ]]; then
  read -r -p "Run IMOS setup wizard (models, services, integrations)? [Y/n]: " RUN_WIZARD
  if [[ ! "$RUN_WIZARD" =~ ^[Nn]$ ]]; then
    "$VENV_PY" -c "
from pathlib import Path
from setup.wizard import run_setup_wizard
run_setup_wizard(Path('$REPO_DIR'), Path('$REPO_DIR'), forced=True)
" || true
  fi
else
  ok "Non-interactive install — run: imos  then  /model add  or  python -m setup.wizard"
fi

echo ""
echo -e "${O}  ========================================================${X}"
echo -e "${W}    IMOS is installed${X}"
echo -e "${O}  ========================================================${X}"
echo ""
echo -e "  Start IMOS:              ${W}imos${X}"
echo -e "  Dashboard:               ${W}http://127.0.0.1:7070${X}  or  ${W}imos dashboard${X}"
echo -e "  All services:            ${W}imos${X}  →  ${W}/services${X}"
echo -e "  Add any model:           ${W}/model add <type> <model-id> [key] [base_url]${X}"
echo -e "  Provider types:          ${W}/model types${X}"
echo -e "  Re-run setup wizard:     ${W}python -m setup.wizard${X}  (from repo)"
echo -e "  Repository:              ${D}$REPO_URL${X}"
echo ""
