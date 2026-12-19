#!/bin/bash
# GIMP
# ppa with newest version (falls back to standard repo if PPA does not publish for current Ubuntu release)
# from https://wiki.ubuntuusers.de/GIMP/
export DEBIAN_FRONTEND=noninteractive
sudo add-apt-repository -y ppa:ubuntuhandbook1/gimp-3 || true
sudo apt update
sudo apt install -y gimp
