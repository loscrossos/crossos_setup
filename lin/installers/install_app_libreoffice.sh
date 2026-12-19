#!/bin/bash
# LIBRE OFFICE
# only the most needed packages: writer, calc and impress
export DEBIAN_FRONTEND=noninteractive
sudo apt-get install -y --no-install-recommends libreoffice-gtk3 libreoffice-writer libreoffice-calc libreoffice-impress
