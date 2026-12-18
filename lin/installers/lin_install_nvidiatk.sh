#!/bin/bash
# Install NVIDIA CUDA Toolkit from NVIDIA's official network repository (snap-free).
# Usage: sudo ./lin_install_nvidiatk.sh [ubuntu2404|ubuntu2604]

if [[ $EUID -ne 0 ]]; then
    echo "Please run this script as root: sudo $0 [ubuntu2404|ubuntu2604]"
    exit 1
fi

UBUNTU_REPO="${1:-ubuntu2404}"
ARCH=$(uname -m)
case "$ARCH" in
    x86_64)
        CUDA_ARCH="x86_64"
        ;;
    aarch64|arm64)
        CUDA_ARCH="sbsa"
        ;;
    *)
        echo "Unsupported architecture for NVIDIA CUDA repo: $ARCH"
        exit 1
        ;;
esac

# Remove outdated distro CUDA toolkit if installed
apt-get -y --purge remove nvidia-cuda-toolkit

KEYRING_DEB="/tmp/cuda-keyring_1.1-1_all.deb"
KEYRING_URL="https://developer.download.nvidia.com/compute/cuda/repos/${UBUNTU_REPO}/${CUDA_ARCH}/cuda-keyring_1.1-1_all.deb"

echo "Downloading NVIDIA CUDA keyring from ${KEYRING_URL}..."
wget -qO "$KEYRING_DEB" "$KEYRING_URL" || {
    echo "Failed to download CUDA keyring from ${KEYRING_URL}"
    exit 1
}

dpkg -i "$KEYRING_DEB"
rm -f "$KEYRING_DEB"

apt-get update
apt-get -y install cuda-toolkit

# Add CUDA Toolkit to global PATH using the version-agnostic /usr/local/cuda symlink
CUDA_PATH="/usr/local/cuda"
PROFILE_FILE="/etc/profile.d/cuda.sh"

echo "Creating global CUDA environment setup at $PROFILE_FILE"
cat > "$PROFILE_FILE" <<EOF
export PATH=${CUDA_PATH}/bin:\$PATH
export LD_LIBRARY_PATH=${CUDA_PATH}/lib64:\$LD_LIBRARY_PATH
EOF

chmod +x "$PROFILE_FILE"

echo "CUDA environment set globally for future sessions."
echo "To activate it now, run: source $PROFILE_FILE"
