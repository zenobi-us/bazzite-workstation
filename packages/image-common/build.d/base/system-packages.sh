#!/usr/bin/env bash
# These packages must survive desktop removal and installation unchanged.
set -euo pipefail

while IFS=' ' read -r name nevra; do
    case "$name" in
        kernel*|kmod-*|nvidia-*|libnvidia-*|*firmware*|bootc|bootupd|NetworkManager|systemd*|dracut*|grub2-*|shim-*|ostree*|rpm-ostree*)
            printf '%s\n' "$nevra"
            ;;
    esac
done < <(rpm -qa --qf '%{NAME} %{NEVRA}\n') | sort
