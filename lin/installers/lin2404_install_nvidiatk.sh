#!/bin/bash
# Wrapper for backwards compatibility; delegates to the unified NVIDIA CUDA network installer for Ubuntu 24.04.
exec "$(dirname "$0")/lin_install_nvidiatk.sh" ubuntu2404
