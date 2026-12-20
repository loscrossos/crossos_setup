#!/bin/bash

# Ensure common user, Homebrew, and IDE CLI paths are available (including under `sudo -H -u <user>`)
export PATH="$HOME/.local/bin:$HOME/.opencode/bin:/opt/homebrew/bin:/usr/local/bin:/Applications/Visual Studio Code.app/Contents/Resources/app/bin:/Applications/VSCodium.app/Contents/Resources/app/bin:$PATH"

# Ensure user CLI bin directories are on PATH in ~/.zshrc for future interactive shells
ZSHRC="$HOME/.zshrc"
if ! grep -qs '# crossos-user-cli-path' "$ZSHRC" 2>/dev/null; then
  {
    echo ''
    echo '# crossos-user-cli-path'
    echo 'export PATH="$HOME/.local/bin:$HOME/.opencode/bin:$PATH"'
  } >> "$ZSHRC"
fi

# configure git-xet for this user account if installed (writes to ~/.gitconfig)
if command -v git-xet &> /dev/null; then
  git xet install
fi

# Per-user AI coding CLIs (installed per-user so built-in auto-updates work without admin rights)
echo "Installing Claude Code CLI (per-user)..."
curl -fsSL https://claude.ai/install.sh | bash || echo "Warning: Claude Code CLI install failed."

echo "Installing OpenCode CLI (per-user)..."
curl -fsSL https://opencode.ai/v2/install | bash || echo "Warning: OpenCode CLI install failed."

echo "Installing Google Antigravity CLI (agy, per-user)..."
curl -fsSL https://antigravity.google/cli/install.sh | bash || echo "Warning: Antigravity CLI (agy) install failed."

#setup code and codium with plugins


# install extensions
# --list-extensions
# --uninstall-extension
# --disable-extensions
if command -v code &> /dev/null; then
  # python highlighting
  code --install-extension ms-python.python
  # code intelligence an autocomlete
  code --install-extension ms-python.vscode-pylance
  # display mermaid text definitions as diagrams
  code --install-extension bierner.markdown-mermaid
  # autoindent
  code --install-extension KevinRose.vsc-python-indent
  # code intelligence for toml: colors, validation
  code --install-extension tamasfe.even-better-toml
  # autocreate documentation strings if you start to type a comment directly under a function
  code --install-extension njpwerner.autodocstring
  # graphically see git and perform actions on it
  code --install-extension mhutchie.git-graph
  # manage docker containers
  code --install-extension ms-azuretools.vscode-docker
  # linter: formats code to standards and shows erros in code
  #code --install-extension charliermarsh.ruff
  # show the latest version of a library when browsing dependencie
  code --install-extension pflannery.vscode-versionlens
fi


if command -v codium &> /dev/null; then
  # install extensions
  #--list-extensions
  #--uninstall-extension
  #--disable-extensions
  #display mermaid text definitions as diagrams
  codium --install-extension bierner.markdown-mermaid
  # linter: formats code to standards and shows erros in code
  #codium --install-extension charliermarsh.ruff
  # autoindent
  codium --install-extension KevinRose.vsc-python-indent
  #graphically see git and perform actions on it
  codium --install-extension mhutchie.git-graph
  #manage docker containers
  codium --install-extension ms-azuretools.vscode-docker
  # python highlighting
  codium --install-extension ms-python.python
  # autocreate documentation strings if you start to type a comment directly under a function
  codium --install-extension njpwerner.autodocstring
  # code intelligence for toml: colors, validation
  codium --install-extension tamasfe.even-better-toml

  # code intelligence an autocomlete. try to install if the licence ever allows it
  codium --install-extension ms-python.vscode-pylance
  #replacement for pylance on codium as pylances EULA does not allow it on codium
  codium --install-extension ms-pyright.pyright
  # show the latest version of a library when browsing dependencies
  codium --install-extension pflannery.vscode-versionlens
fi
