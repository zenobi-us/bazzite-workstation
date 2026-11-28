#!/bin/bash
set -ouex pipefail

# Native tools let kcli and other libvirt clients use host KVM without a Flatpak runtime.
# The headers let isolated Python environments build libvirt bindings.
dnf5 install -y \
    libvirt-client \
    libvirt-daemon-kvm \
    libvirt-devel \
    qemu-kvm

# Existing bootc deployments need package state directories in persistent /var.
install -Dm644 assets.d/virtualization/libvirt.tmpfiles \
    /usr/lib/tmpfiles.d/bazzite-workstation-virtualization.conf
