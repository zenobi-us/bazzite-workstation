#!/usr/bin/env bash
# Reject upstream driver changes that would silently change GPU support.
set -euo pipefail

driver="${1:?modern or legacy driver policy required}"
version="$(rpm -q --qf '%{VERSION}' nvidia-driver)"
kmod_version="$(rpm -q --qf '%{VERSION}' kmod-nvidia)"
[[ "$version" == "$kmod_version" ]] || {
    echo 'NVIDIA userspace and kernel module package versions differ' >&2
    exit 1
}
case "$driver" in
    legacy)
        [[ "$version" == 580.* ]] || {
            echo 'Legacy NVIDIA images require the proprietary 580 driver branch' >&2
            exit 1
        }
        expected_license=NVIDIA
        ;;
    modern)
        [[ "${version%%.*}" -gt 580 ]] || {
            echo 'Modern NVIDIA images require an open driver newer than branch 580' >&2
            exit 1
        }
        expected_license='Dual MIT/GPL'
        ;;
    *) echo 'Driver policy must be modern or legacy' >&2; exit 1 ;;
esac

modules=0
while IFS= read -r -d '' module; do
    kernel="${module#/usr/lib/modules/}"
    kernel="${kernel%%/*}"
    [[ "$(modinfo -F version "$module")" == "$version" ]]
    [[ "$(modinfo -F license "$module")" == "$expected_license" ]]
    [[ "$(modinfo -F vermagic "$module")" == "$kernel "* ]]
    modules=$((modules + 1))
done < <(find /usr/lib/modules -type f -name 'nvidia.ko*' -print0)
[[ "$modules" -gt 0 ]] || { echo 'No NVIDIA kernel module found' >&2; exit 1; }
printf 'Verified %s NVIDIA %s against %s installed kernel module(s)\n' "$driver" "$version" "$modules"
