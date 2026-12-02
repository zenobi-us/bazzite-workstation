#!/usr/bin/env bash
# Keep Bazzite's kernel and hardware integration, but remove inherited desktops.
set -euo pipefail

scripts="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
driver="${1:?modern or legacy driver policy required}"
bash "$scripts/verify-driver.sh" "$driver"
rpm -q bootc kernel-core NetworkManager systemd linux-firmware
mkdir -p /usr/share/bazzite-workstation
bash "$scripts/system-packages.sh" > /usr/share/bazzite-workstation/base-packages.txt

remove=()
while IFS= read -r package; do
    case "$package" in
        gnome-*|gdm|gdm-*|mutter|mutter-*|plasma-*|kwin|kwin-*|sddm|sddm-*|xdg-desktop-portal-gnome|xdg-desktop-portal-kde|steamdeck-gnome-presets|steamdeck-kde-presets)
            remove+=("$package")
            ;;
    esac
done < <(rpm -qa --qf '%{NAME}\n' | sort -u)
# Include any additional session providers introduced by an upstream update.
for session in /usr/share/wayland-sessions/*.desktop /usr/share/xsessions/*.desktop; do
    [[ -e "$session" ]] || continue
    remove+=("$(rpm -qf --qf '%{NAME}' "$session")")
done
if ((${#remove[@]})); then
    dnf5 --disable-repo='*' remove -y --no-autoremove "${remove[@]}"
fi

bash "$scripts/system-packages.sh" > /tmp/base-packages.after
diff -u /usr/share/bazzite-workstation/base-packages.txt /tmp/base-packages.after
rm /tmp/base-packages.after
bash "$scripts/verify-driver.sh" "$driver"
for session in /usr/share/wayland-sessions/*.desktop /usr/share/xsessions/*.desktop; do
    [[ ! -e "$session" ]] || { echo "Desktop session remains: $session" >&2; exit 1; }
done
for package in gdm sddm gnome-shell plasma-workspace; do
    if rpm -q "$package"; then
        echo "Desktop package remains: $package" >&2
        exit 1
    fi
done
rm -f /etc/systemd/system/display-manager.service
systemctl set-default multi-user.target
dnf5 clean all
