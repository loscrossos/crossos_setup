#!/bin/bash
# install_dev_ide

# Disable Homebrew interactive confirmation prompts (default ask mode since Homebrew 6.0+)
unset HOMEBREW_ASK
export HOMEBREW_NO_ASK=1
export HOMEBREW_NO_ENV_HINTS=1
export NONINTERACTIVE=1

# VS CODE
brew install --cask visual-studio-code


# CODIUM
brew install --cask vscodium
