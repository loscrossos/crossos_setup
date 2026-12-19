#!/bin/bash
# VERACRYPT
# from: https://launchpad.net/~unit193/+archive/ubuntu/encryption
export DEBIAN_FRONTEND=noninteractive
sudo add-apt-repository -y ppa:unit193/encryption || true
sudo apt update
sudo apt-get install -y veracrypt
