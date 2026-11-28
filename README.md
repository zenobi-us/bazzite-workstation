# bazzite-workstation images

Mise monorepo for building bootc images from shared customizations.

## Layout

- `images/<id>/` — image Containerfile, image-only build scripts, disk configs, and `mise.toml`
- `packages/image-common/` — build scripts and assets shared by every image
- `templates/image/` — scaffold for new image projects
- `.mise/tasks/image/` — shared image build, disk-image, VM, and utility task implementations
- `.mise/tasks/repo/` — repository validation task implementations
- `mise.toml` task definitions — per-image task wiring to the shared task files
- `.github/workflows/` — OCI and disk-image build matrices

## Build

Mise uses `//`-prefixed paths for monorepo tasks:

```bash
mise tasks
mise run //images/bazzite-workstation:build
mise run //images/bazzite-workstation:lint
mise run //packages/image-common:lint
```

Convenience tasks target `bazzite-workstation` by default:

```bash
mise run build
mise run build-qcow2
mise run build-iso
mise run lint
```

Select another image with environment variables:

```bash
IMAGE_PROJECT=bazzite-workstation-legacy-nvidia \
IMAGE_NAME=bazzite-workstation-legacy-nvidia mise run build
```

Podman builds use repository root as context so each Containerfile can copy its image project and `packages/image-common`.

### CI action compatibility

The build workflows use SHA-pinned actions with the Node.js 24 runtime on
GitHub-hosted Ubuntu 24.04 runners. Buildah Build v3 sets `squash: false` to
preserve the v2 layer behavior. Push To Registry v3 preserves tag case; the
configured metadata rules produce lowercase tags. Registry login, publishing,
and signing remain restricted to default-branch runs, not pull requests.

The disk workflow also pins `osbuild/bootc-image-builder-action` to a full commit
SHA because repository policy rejects branch references. That action is
deprecated upstream; this pin retains its existing input and output contract.
Disk jobs use AMD64 runners unless a manual dispatch selects ARM64. The workflow
passes absolute config paths so Podman mounts the files instead of treating
their repository-relative paths as named volumes.

### ISO builder repository fallback

ISO jobs use a digest-pinned builder from `packages/iso-builder/`. It rebuilds
image-builder 89.0.0 at commit `9b33f1f37f55a72a189d71f467aa2aa9dbb1142f`
with a small legacy ISO repository-lookup patch. qcow2 jobs keep the upstream
builder.

When the image's `ID` has no installer repository, the patch tries its ordered
`ID_LIKE` entries with the same version, architecture, and image type. Bazzite 45
can therefore use the existing Fedora 45 installer repositories and their GPG
keys. Direct repository matches take precedence. Other lookup errors stop the
build. The patch does not change the payload's `/etc/os-release` or disable GPG
checks.

Rebuild the patched builder and run its regression checks:

```bash
mise run //packages/iso-builder:build
```

To update it, pin the upstream source commit and runtime image digest in the
Containerfile, refresh the patch, and rebuild. Publish the tested builder and
update only the ISO builder digest in `.github/workflows/build-disk.yml`.
The published GHCR builder package must allow anonymous pulls; the disk jobs do
not send registry credentials. New GHCR packages are private by default, so set
the builder package's visibility to public after its first publication.
Validate all three ISO manifests, build the ISOs, and test a disposable VM
installation before changing that digest.

## Native virtualization

Shared workstation customizations install `libvirt-client`, `libvirt-daemon-kvm`,
`libvirt-devel`, and `qemu-kvm`. Native clients can use libvirt without a Flatpak
runtime. The development headers support Python libvirt bindings in isolated
environments.

[kcli supports libvirt and KVM](https://kcli.readthedocs.io/en/latest/). Use its
`kvm` provider with `qemu:///system`. Install kcli separately with your preferred
client tool manager.

After you build an image, check native libvirt startup and storage:

```bash
mise run //packages/image-common:test-virtualization
```

Set `IMAGE_NAME` and `DEFAULT_TAG` to check another image tag.
The check runs in a disposable container. It creates a qcow2 volume and checks its format and capacity.
The check does not boot a guest or change the host's libvirt services.

The shared build step does not add users to the `libvirt` group or create VM
networks and storage pools. Complete these steps after you boot the updated image.

### Start the host daemons

If `libvirtd.service` is active, follow the
[libvirt migration procedure](https://libvirt.org/daemons.html#switching-to-modular-daemons)
before you enable the modular sockets. Do not stop a daemon that manages running VMs.

Enable the local sockets:

```bash
sudo systemctl enable --now virtqemud.socket virtnetworkd.socket \
  virtstoraged.socket virtnodedevd.socket virtnwfilterd.socket \
  virtsecretd.socket virtinterfaced.socket
```

Check the system connection:

```bash
virsh --connect qemu:///system list --all
virsh --connect qemu:///system pool-list --all
virsh --connect qemu:///system net-list --all
```

If polkit requests administrator authorization, authorize the connection.
Keep the packaged socket permissions and polkit policy. Do not disable libvirt authentication.

System-mode write access gives root-equivalent control. Grant this access only to trusted operators.
If you need access without an authorization prompt, add your account to the `libvirt` group:

```bash
sudo usermod -aG libvirt "$USER"
```

Then log out and log in before you run kcli.

### Prepare storage

If no `default` pool exists, create a directory pool:

```bash
virsh --connect qemu:///system pool-define-as default dir --target /var/lib/libvirt/images
virsh --connect qemu:///system pool-build default
virsh --connect qemu:///system pool-start default
virsh --connect qemu:///system pool-autostart default
```

If an existing pool is inactive, start that pool. Do not replace its definition.
Keep VM disks under `/var/lib/libvirt/`, not under `/usr`.

### Prepare a VM network

Use an existing network when it meets the plan's requirements. If no suitable
network exists, create one before you run the plan.

If `default` already exists, use its definition or choose another network name.
Select the same network name in your kcli plan. Do not overwrite an existing network.

Before you use this example, check the host routes with `ip route`.
If `192.168.122.0/24` overlaps an existing route, select another subnet and change the XML.

```bash
cat > /tmp/libvirt-default-network.xml <<'EOF'
<network>
  <name>default</name>
  <forward mode='nat'/>
  <ip address='192.168.122.1' netmask='255.255.255.0'>
    <dhcp>
      <range start='192.168.122.2' end='192.168.122.254'/>
    </dhcp>
  </ip>
</network>
EOF
virsh --connect qemu:///system net-define /tmp/libvirt-default-network.xml
virsh --connect qemu:///system net-start default
virsh --connect qemu:///system net-autostart default
```

## Persistent application state

The image stores initial ZeroTier and Unsloth files under `/usr/share/factory/var`.
At boot, systemd-tmpfiles copies these files to their writable `/var` paths.
It copies a directory only when the destination is absent or empty.
It does not merge files into an existing installation.
Systemd-tmpfiles also creates libvirt state directories with the package modes and owners.

Unsloth keeps its repository at `/var/opt/unsloth` and its environment at
`/var/opt/unsloth-home`. These paths remain writable because Unsloth installs,
updates, and stores application data there. An OS image update does not replace
an existing Unsloth installation. Use the
[Unsloth update procedure](https://github.com/unslothai/unsloth#readme)
to update an existing installation. Run the installer with
`HOME=/var/opt/unsloth-home` to use the service's installation.

The shared build restores inherited factory files before it updates applications.
After the build, it stores the new defaults in `/usr/share/factory/var` again.
Image builds treat bootc lint warnings as errors.

## Bootc deployment

These images are bootc container images. Use bootc commands for host deployment
and inspection:

```bash
sudo bootc switch --transport registry ghcr.io/zenobi-us/bazzite-workstation:latest
bootc status
sudo bootc rollback
```

`bootc switch` stages a new image deployment. Reboot to boot into it. Use
`bootc status` before and after a switch. Use `bootc rollback` when the new
deployment does not work. Use `rpm-ostree rebase` only for systems that still
require the rpm-ostree compatibility workflow; it is not the default for these
bootc images.

## Available images

- `bazzite-workstation` — the standard customized workstation image.
- `bazzite-workstation-legacy-nvidia` — a proprietary NVIDIA variant intended
  for legacy Pascal/GP107 hardware. See its
  [`README.md`](images/bazzite-workstation-legacy-nvidia/README.md) for driver
  checks and post-boot validation.

## Add an image

Create a new `images/<id>/` project with a `mise.toml` and image-specific build files,
using `templates/image/` as the scaffold. The image `mise.toml` wires its tasks to
`.mise/tasks/image/` and overrides `IMAGE_NAME` and `IMAGE_PROJECT` for the image.
Then:

1. Add image-specific scripts under `images/<id>/build.d/`.
2. Set registry owner in `images/<id>/disk/iso.toml`.
3. Add the image entry to matrices in `.github/workflows/build.yml` and `.github/workflows/build-disk.yml`.
4. Run `mise run //images/<id>:build`.

Every image Containerfile must retain `RUN bootc container lint --fatal-warnings`.

## Signing

Keep `cosign.key` local and ignored. Store private key in GitHub Actions secret `SIGNING_SECRET`; commit only `cosign.pub`.

## Testing image

`bazzite-workstation-testing` is a separate Fedora 45 NVIDIA GNOME image.
It follows `ghcr.io/ublue-os/bazzite-gnome-nvidia:testing-45`; the stable image keeps its existing base.
The testing image reuses `packages/image-common`, including the shared workstation scripts.
It does not inherit the upstream DX developer tool bundle.

Build and lint the testing project:

```bash
mise run //images/bazzite-workstation-testing:lint
mise run //images/bazzite-workstation-testing:build
```

The container workflow publishes it separately as `ghcr.io/zenobi-us/bazzite-workstation-testing:latest`.
Disk builds use its own installer target, artifact names, and S3 prefix.
The existing stable image and installer target remain unchanged.

After the workflow publishes the image, switch an existing workstation:

```bash
sudo bootc switch --transport registry ghcr.io/zenobi-us/bazzite-workstation-testing:latest
systemctl reboot
```

Testing updates can break graphics, login, or other desktop features. Keep a working rollback deployment.
To return to the previous deployment, run `sudo bootc rollback` and reboot.
To select the stable image explicitly, run `sudo bootc switch --transport registry ghcr.io/zenobi-us/bazzite-workstation:latest` and reboot.

### Deskflow clipboard support

The image build requires GNOME Shell, Mutter, and the GNOME portal to be version 51 or newer.
The Fedora 45 base supplies the coordinated compositor and portal changes that GNOME 50 lacks.
See the [GNOME portal 51 implementation](https://github.com/GNOME/xdg-desktop-portal-gnome/blob/51.0/src/inputcapture.c).

After booting the testing image, check the active portal:

```bash
gdbus call --session \
  --dest org.freedesktop.portal.Desktop \
  --object-path /org/freedesktop/portal/desktop \
  --method org.freedesktop.DBus.Properties.Get \
  org.freedesktop.portal.InputCapture version
```

Expect version 2 or higher; upstream GNOME portal 51 advertises version 3.
Restart Deskflow, approve clipboard access if prompted, and test text copy/paste in both directions.
An image build cannot verify clipboard transfer in a live GNOME session.

The shared scripts install `zsh` explicitly before selecting it as the default shell.
The full build passes `bootc container lint` with warnings from the existing customizations: `/run/dnf`, the ZeroTier account, and files under `/var`.
In particular, application files baked into `/var` do not replace existing deployment state automatically.
Review these warnings before deployment; this variant does not change the shared application storage layout.
