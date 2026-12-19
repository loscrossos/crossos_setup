#!/bin/bash
# TEAMVIEWER
# from the official site
# the first install is manually. teamviewer installs a repository so that it is updated automatically.
export DEBIAN_FRONTEND=noninteractive
wget -qO /tmp/teamviewer_amd64.deb https://download.teamviewer.com/download/linux/teamviewer_amd64.deb
sudo apt install -y -f /tmp/teamviewer_amd64.deb
rm -f /tmp/teamviewer_amd64.deb
