#!/usr/bin/env bash
# Replace upstream image identity so system tools refer to the selected variant.
set -euo pipefail

image_dir="${1:?image project directory required}"
metadata="$image_dir/image.json"
name="$(jq -er .name "$metadata")"
channel="$(jq -er .channel "$metadata")"
driver="$(jq -er .driver "$metadata")"
desktop="$(jq -er .desktop "$metadata")"
if [[ "$(jq -er .kind "$metadata")" == workstation ]]; then
    jq -e --slurpfile child "$metadata" \
        '.name == $child[0].parent and .channel == $child[0].channel and
         .driver == $child[0].driver and .kind == "base"' \
        /usr/share/bazzite-workstation/image.json
fi
common="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
bash "$common/build.d/base/verify-driver.sh" "$driver"
bash "$common/build.d/base/system-packages.sh" > /tmp/final-packages.after
diff -u /usr/share/bazzite-workstation/base-packages.txt /tmp/final-packages.after
rm /tmp/final-packages.after
install -m 0644 "$metadata" /usr/share/bazzite-workstation/image.json

case "$desktop" in
    none) base=bazzite ;;
    gnome) base=silverblue ;;
    kde) base=kinoite ;;
    *) echo 'Unknown desktop in image metadata' >&2; exit 1 ;;
esac
jq --arg name "$name" --arg channel "$channel" --arg base "$base" \
    '."image-name" = $name | ."image-vendor" = "zenobi-us" |
     ."image-ref" = ("ostree-image-signed:docker://ghcr.io/zenobi-us/" + $name) |
     ."image-tag" = "latest" | ."image-branch" = $channel | ."base-image-name" = $base' \
    /usr/share/ublue-os/image-info.json > /tmp/image-info.json
install -m 0644 /tmp/image-info.json /usr/share/ublue-os/image-info.json
rm /tmp/image-info.json
