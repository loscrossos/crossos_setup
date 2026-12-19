#!/bin/bash
# Silently install Audacity with FFmpeg shared libraries enabled for all users on macOS.
# Run from an admin account (prompts for sudo when linking system-wide Audacity libs).

# Disable Homebrew interactive confirmation prompts (default ask mode since Homebrew 6.0+)
unset HOMEBREW_ASK
export HOMEBREW_NO_ASK=1
export HOMEBREW_NO_ENV_HINTS=1
export NONINTERACTIVE=1
export HOMEBREW_FORCE_BREWED_CURL=1

# Ensure FFmpeg (with shared dylibs) is installed
script -q /dev/null brew install --formula ffmpeg

# Install or upgrade Audacity cask into /Applications
if brew list --cask audacity >/dev/null 2>&1; then
    script -q /dev/null brew upgrade --cask audacity
elif [ -d "/Applications/Audacity.app" ]; then
    script -q /dev/null brew install --cask --force audacity
else
    script -q /dev/null brew install --cask audacity
fi

# Link Homebrew FFmpeg shared libraries into Audacity's system-wide auto-detect folder for all users
BREW_PREFIX="$(brew --prefix 2>/dev/null)"
FFMPEG_LIB_DIR="${BREW_PREFIX}/opt/ffmpeg/lib"
if [ ! -d "$FFMPEG_LIB_DIR" ]; then
    FFMPEG_LIB_DIR="${BREW_PREFIX}/lib"
fi

AUDACITY_LIBS_DIR="/Library/Application Support/audacity/libs"
if [ -d "$FFMPEG_LIB_DIR" ]; then
    sudo mkdir -p "$AUDACITY_LIBS_DIR"
    sudo chmod 0755 "$AUDACITY_LIBS_DIR"
    for lib in "$FFMPEG_LIB_DIR"/libavformat*.dylib "$FFMPEG_LIB_DIR"/libavcodec*.dylib "$FFMPEG_LIB_DIR"/libavutil*.dylib "$FFMPEG_LIB_DIR"/libswresample*.dylib "$FFMPEG_LIB_DIR"/libswscale*.dylib; do
        if [ -e "$lib" ]; then
            sudo ln -sf "$lib" "$AUDACITY_LIBS_DIR/$(basename "$lib")"
        fi
    done
    echo "CrossOS: Linked FFmpeg libraries into $AUDACITY_LIBS_DIR for Audacity."
else
    echo "CrossOS: Warning - FFmpeg lib directory not found at $FFMPEG_LIB_DIR"
fi
