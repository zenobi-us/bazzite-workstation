#!/usr/bin/env bash
# Install only the selected desktop; base hardware packages must not change.
set -euo pipefail

desktop="${1:?gnome or kde desktop required}"
case "$desktop" in
    gnome)
        packages=(gnome-shell gnome-session-wayland-session gnome-control-center
            gnome-settings-daemon gdm mutter nautilus ptyxis
            xdg-desktop-portal-gnome xdg-desktop-portal-gtk)
        manager=gdm
        session=/usr/share/wayland-sessions/gnome.desktop
        other=plasma-workspace
        ;;
    kde)
        packages=(plasma-desktop plasma-workspace sddm sddm-breeze plasma-nm
            plasma-pa powerdevil polkit-kde dolphin konsole
            xdg-desktop-portal-kde xdg-desktop-portal-gtk)
        manager=sddm
        session=/usr/share/wayland-sessions/plasma.desktop
        other=gnome-shell
        ;;
    *) echo 'Desktop must be gnome or kde' >&2; exit 1 ;;
esac

# Fedora's GNOME session requires the architecture-qualified Xwayland provider;
# the Terra replacement inherited from KDE does not provide that dependency.
if [[ "$desktop" == gnome ]] && rpm -q terra-xorg-x11-server-Xwayland; then
    dnf5 swap -y terra-xorg-x11-server-Xwayland xorg-x11-server-Xwayland
fi

dnf5 install -y --setopt=install_weak_deps=False \
    --exclude='kernel*' --exclude='kmod-*' --exclude='*nvidia*' --exclude='*firmware*' \
    "${packages[@]}"
base_scripts="$(cd "$(dirname "${BASH_SOURCE[0]}")/../base" && pwd)"
bash "$base_scripts/system-packages.sh" > /tmp/desktop-packages.after
diff -u /usr/share/bazzite-workstation/base-packages.txt /tmp/desktop-packages.after
rm /tmp/desktop-packages.after
rpm -q "${packages[@]}"
[[ -f "$session" ]]
if rpm -q "$other"; then
    echo "Unexpected desktop installed: $other" >&2
    exit 1
fi

mkdir -p /etc/xdg/xdg-desktop-portal
printf '[preferred]\ndefault=%s;gtk;\n' "$desktop" \
    > "/etc/xdg/xdg-desktop-portal/${desktop}-portals.conf"
# An explicit preset also applies the selected manager on first boot.
printf 'enable %s.service\n' "$manager" > /usr/lib/systemd/system-preset/00-workstation-desktop.preset
systemctl enable --force "$manager.service"
systemctl set-default graphical.target
dnf5 clean all
