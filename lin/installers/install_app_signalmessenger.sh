#!/bin/bash
# SIGNAL MESSENGER
# from https://signal.org/download/linux/
export DEBIAN_FRONTEND=noninteractive
wget -qO- https://updates.signal.org/desktop/apt/keys.asc | gpg --dearmor > /tmp/signal-desktop-keyring.gpg
sudo install -D -o root -g root -m 644 /tmp/signal-desktop-keyring.gpg /usr/share/keyrings/signal-desktop-keyring.gpg
echo 'deb [arch=amd64 signed-by=/usr/share/keyrings/signal-desktop-keyring.gpg] https://updates.signal.org/desktop/apt xenial main' | sudo tee /etc/apt/sources.list.d/signal-xenial.list > /dev/null
rm -f /tmp/signal-desktop-keyring.gpg
sudo apt update
sudo apt install -f -y signal-desktop
