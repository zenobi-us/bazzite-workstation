#!/usr/bin/bash
# Keep initial application state in /usr so tmpfiles can prepare writable /var paths.
set -euo pipefail

common_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

for directory in /var/lib/zerotier-one /var/opt/unsloth /var/opt/unsloth-home; do
    if [[ -d "$directory" ]]; then
        factory="/usr/share/factory$directory"
        mkdir -p "$(dirname "$factory")"
        rm -rf "$factory"
        mv "$directory" "$factory"
    fi
done

install -Dm644 "$common_dir/assets.d/bootc/bazzite-workstation.tmpfiles" \
    /usr/lib/tmpfiles.d/bazzite-workstation.conf

# Package installation leaves runtime files and repository counters in the image.
rm -rf /run/dnf /run/gluster /run/libvirt /run/selinux-policy /var/lib/dnf/repos
