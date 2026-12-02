# Bazzite NVIDIA base and workstation images

Build and deploy explicit bootc images for NVIDIA systems. This guide is for image maintainers and workstation users. Updated 2026-11-20.

## Overview

Choose one of twelve image projects. Four desktop-free bases provide driver and channel choices; eight workstation children add GNOME or KDE and shared workstation tools.

No project is selected by default. These definitions do not establish successful builds, installer boots, or hardware compatibility. Validate your graphics hardware before deployment.

- **Choose an image:** [Select an image](#select-an-image).
- **Build locally:** [Build an explicit project](#build-an-explicit-project).
- **Create installers:** [Build and run workstation installers](#build-and-run-workstation-installers).
- **Deploy or migrate:** [Switch and roll back deployments](#switch-and-roll-back-deployments).
- **Validate graphics:** [Validate drivers and desktop sessions](#validate-drivers-and-desktop-sessions).
- **Maintain images:** [Maintain the repository](#maintain-the-repository).

## Select an image

All images target x86_64. Published references use `ghcr.io/zenobi-us/<image>:latest`. The table lists every project; testing is part of the image name, not a replacement for the publication tag.

| Image project | Channel | Driver | Desktop | Parent |
| --- | --- | --- | --- | --- |
| `bazzite-nvidia` | stable | modern open | none | upstream |
| `bazzite-legacy-nvidia` | stable | proprietary 580/LTS | none | upstream |
| `bazzite-nvidia-testing` | testing | modern open | none | upstream |
| `bazzite-legacy-nvidia-testing` | testing | proprietary 580/LTS | none | upstream |
| `bazzite-workstation-gnome-nvidia` | stable | modern open | GNOME | `bazzite-nvidia` |
| `bazzite-workstation-kde-nvidia` | stable | modern open | KDE | `bazzite-nvidia` |
| `bazzite-workstation-gnome-legacy-nvidia` | stable | proprietary 580/LTS | GNOME | `bazzite-legacy-nvidia` |
| `bazzite-workstation-kde-legacy-nvidia` | stable | proprietary 580/LTS | KDE | `bazzite-legacy-nvidia` |
| `bazzite-workstation-gnome-nvidia-testing` | testing | modern open | GNOME | `bazzite-nvidia-testing` |
| `bazzite-workstation-kde-nvidia-testing` | testing | modern open | KDE | `bazzite-nvidia-testing` |
| `bazzite-workstation-gnome-legacy-nvidia-testing` | testing | proprietary 580/LTS | GNOME | `bazzite-legacy-nvidia-testing` |
| `bazzite-workstation-kde-legacy-nvidia-testing` | testing | proprietary 580/LTS | KDE | `bazzite-legacy-nvidia-testing` |

The table is a reference for comparing names and parent relationships. On narrow screens, use the explicit project names in commands below.

### Choose the driver family

Modern bases follow `ghcr.io/ublue-os/bazzite-nvidia-open:stable` or `:testing`, retaining upstream's open NVIDIA kernel-module family. Legacy bases follow `ghcr.io/ublue-os/bazzite-nvidia:stable` or `:testing`, retaining upstream's proprietary NVIDIA 580 long-term-support (LTS) driver and LTS kernel.

The upstream image name alone does not describe its driver branch. The legacy policy depends on upstream continuing to supply the 580/LTS combination. Check the selected image's package metadata before deploying; these moving source tags are not version pins.

Use modern images only on hardware supported by NVIDIA's open kernel modules. Older hardware, including Maxwell, Pascal, and Volta, needs the legacy family and hardware validation. Neither family is a compatibility guarantee.

### Understand desktop-free bases

Desktop-free means no GNOME Shell, Plasma desktop session, or graphical display manager. Bases retain upstream boot, kernel, firmware, networking, and NVIDIA support. Shared libraries may remain where system packages require them.

Bases do not run the shared workstation application customizations and have no installer or virtual-machine tasks. They are container-only parent images. Workstation children install one desktop explicitly rather than inheriting an upstream desktop.

GNOME children replace the inherited Terra Xwayland package with Fedora's package because the GNOME session requires its architecture-qualified dependency. Driver and kernel packages remain unchanged.

## Build an explicit project

Install mise, Podman, and jq. Use repository-root context for every container build. Select a project with its full mise monorepo task path:

```bash
mise tasks
mise run //images/bazzite-nvidia:build
mise run //images/bazzite-workstation-gnome-nvidia:build
mise run //images/bazzite-workstation-gnome-nvidia:lint
mise run //packages/image-common:lint
```

A selected workstation build first builds its declared base locally. It passes the resulting immutable local image ID to the child's `BASE_IMAGE` argument. It does not pull an unrelated floating parent tagged `latest`.

The four independent families are modern/stable, legacy/stable, modern/testing, and legacy/testing. Container continuous integration (CI) builds each base before its two children. Pull requests can build without registry writes. Publication retains image signing and publishes all twelve images with `latest`, `latest.YYYYMMDD`, and `YYYYMMDD` tags.

To build against an already available immutable parent, provide its registry digest or local image ID explicitly:

```bash
BASE_IMAGE=ghcr.io/zenobi-us/bazzite-nvidia@sha256:<digest> \
  mise run //images/bazzite-workstation-gnome-nvidia:build
```

Replace `<digest>` with the actual digest. A mutable tag is not an immutable parent override. Local builds use rootless Podman by default; `ROOTFUL=true` selects rootful storage when needed.

## Build and run workstation installers

Each workstation has its own `disk/iso.toml` and `disk/disk.toml`. Its installer targets that exact workstation's `ghcr.io/zenobi-us/<name>:latest` reference. There are eight installer configurations; bases have none.

```bash
mise run //images/bazzite-workstation-gnome-nvidia:build-iso
mise run //images/bazzite-workstation-kde-legacy-nvidia:build-iso
mise run //images/bazzite-workstation-kde-legacy-nvidia:run-vm-qcow2
```

Installer builds require sudo and Bootc Image Builder's privileged container. They build the selected workstation and its base with `ROOTFUL=true`, sharing rootful Podman storage with the builder. Outputs stay separate under `output/<project>/`.

The workstation tasks also retain `build-vm`, `rebuild-iso`, `rebuild-qcow2`, `rebuild-raw`, `rebuild-vm`, `run-vm`, `run-vm-iso`, `run-vm-raw`, and `run-vm-qcow2`. The VM default is QCOW2; it never selects a default image project. VM launch requires KVM and exposes the existing QEMU web interface on an available localhost port starting at 8006.

### CI action compatibility

The workflows retain SHA-pinned actions on GitHub-hosted Ubuntu 24.04 runners.
Container and disk jobs use the same Podman build tasks as local builds.
Registry login, publishing, and signing remain restricted to main-branch runs, not pull requests.
Disk jobs target x86_64 and resolve configuration files to absolute paths.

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
Validate all workstation ISO manifests, build the ISOs, and test a disposable VM
installation before changing that digest.



The disk workflow discovers workstation configurations and builds x86_64 QCOW2 and Anaconda ISO artifacts. Manual runs can upload artifacts or use the existing S3 upload option. S3 paths separate every workstation by its project name.

A VM can check installer behavior but cannot prove support for your physical NVIDIA GPU.

### Provision a login account

ISO installers enable Anaconda's account-creation module. Create an administrator account during installation; KDE does not provide a separate first-login account wizard.

QCOW2 and RAW outputs are unprovisioned templates unless you supply user customizations. CI artifacts contain no default credentials. Before booting one for desktop use, build it with a private account configuration:

```bash
umask 077
cp images/bazzite-workstation-kde-legacy-nvidia/disk/disk.toml _build_user.toml
printf '\n[[customizations.user]]\nname = "workstation"\ngroups = ["wheel"]\npassword = "%s"\n' \
  "$(openssl passwd -6)" >> _build_user.toml
mise run //images/bazzite-workstation-kde-legacy-nvidia:build-qcow2 \
  --config "$PWD/_build_user.toml"
```

OpenSSL prompts for the login password and writes its hash into the configuration. Change `workstation` to your chosen account name. Keep this ignored `_build_*` file private and delete it when finished. Use the same `--config` option with `build-raw`.

The [Image Builder user customization reference](https://osbuild.org/docs/user-guide/blueprint-reference/#user) also describes SSH public keys. A password-enabled account is needed for graphical login; an SSH key alone does not provide one.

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
IMAGE_NAME=localhost/bazzite-workstation-gnome-nvidia \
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


## Switch and roll back deployments

Check your current deployment, select an exact workstation reference, and reboot:

```bash
bootc status
sudo bootc switch --transport registry ghcr.io/zenobi-us/bazzite-workstation-gnome-nvidia:latest
systemctl reboot
```

After reboot, inspect `bootc status` again. To return to the previous deployment:

```bash
sudo bootc rollback
systemctl reboot
```

Keep a working rollback deployment, especially when switching channels or drivers. Testing images may break graphics, desktop login, or applications. Changing to stable requires selecting the corresponding stable image name explicitly.

### Migrate from retired project names

The retired names `bazzite-workstation`, `bazzite-workstation-testing`, and `bazzite-workstation-legacy-nvidia` have no aliases or automatic replacements. Choose both your desktop and driver family from the matrix, then run `bootc switch` with that full reference.

For example, a GNOME user choosing the testing modern driver selects `bazzite-workstation-gnome-nvidia-testing`. A KDE user needing the legacy driver selects `bazzite-workstation-kde-legacy-nvidia`. Update automation, registry references, and installer bookmarks to the exact new name. Do not expect retired references to receive these builds.

Use bootc for these deployments. `rpm-ostree rebase` belongs only to hosts that still require the compatibility workflow.

## Validate drivers and desktop sessions

Image definitions and container lint cannot verify physical graphics hardware. Before adopting an image, check its kernel and driver packages, then boot it on the target GPU:

```bash
uname -r
nvidia-smi
modinfo nvidia
bootc status
```

Confirm driver loading, graphical login, display outputs, suspend/resume, and the selected desktop's portal behavior. Test applications and GPU workloads you depend on. Validate legacy images against the expected proprietary 580 driver and LTS kernel; version numbers can change within that policy.

### Check Deskflow clipboard support

If you install Deskflow, GNOME clipboard sharing depends on compatible GNOME Shell, Mutter, and portal versions. Installing Deskflow alone does not prove support.

The [GNOME portal 51 implementation](https://github.com/GNOME/xdg-desktop-portal-gnome/blob/51.0/src/inputcapture.c) includes clipboard-related input-capture support. After booting a suitable GNOME image, inspect the live portal:

```bash
gdbus call --session \
  --dest org.freedesktop.portal.Desktop \
  --object-path /org/freedesktop/portal/desktop \
  --method org.freedesktop.DBus.Properties.Get \
  org.freedesktop.portal.InputCapture version
```

Version 2 or newer is required for that interface's newer capabilities; GNOME portal 51 advertises version 3. Restart Deskflow, grant access when prompted, and test clipboard transfer in both directions. Validate KDE separately through its own portal implementation. No live desktop or clipboard validation is claimed here.

## Maintain the repository

- **Image projects:** `images/<name>/` contains `image.json`, a `Containerfile`, and `mise.toml`. Only workstation projects contain `disk/`.
- **Shared scripts:** `packages/image-common/` separates base preparation, desktop selection, and workstation-only customizations.
- **Shared tasks:** `.mise/tasks/image/` implements image, installer, VM, formatting, and cleanup tasks. `.mise/tasks/repo/` discovers metadata and validates repository structure.
- **Workflow definitions:** `.github/workflows/` contains the container family and workstation installer matrices.

Workstation children retain shared tools such as mise, Podman, zsh, ZeroTier, and Unsloth Studio. Shared customization scripts run only for workstation children. Review scripts for service activation and persistent data behavior before deployment.

Files baked into `/var` do not automatically replace existing host state on later deployments. In particular, review application storage under `/var/opt` and service configuration when switching an existing installation.

### Define image metadata

`image.json` records `name`, `kind`, `channel`, `driver`, `desktop`, `parent`, and `source`. The name must match its project directory. Base metadata uses `desktop: "none"`, a null parent, and an upstream source. Workstation metadata names its parent, selects `gnome` or `kde`, and uses a null source.

The obsolete single-image scaffold was removed because it did not support these base/child contracts. When changing the matrix, update metadata, Containerfiles, project tasks, and workstation installer targets together. Every Containerfile must run `bootc container lint --fatal-warnings`.

### Keep signing keys private

Keep `cosign.key` local and ignored. Store the private key in the GitHub Actions secret `SIGNING_SECRET`; commit only `cosign.pub`. Publishing retains the repository's Cosign signing conventions.

### Prune GHCR images

`.github/workflows/prune-ghcr.yml` runs each Sunday at 03:17 UTC. It only selects
the twelve package names from `.mise/tasks/repo/matrix-image`. Retired packages
and the ISO builder package are outside its scope.

For each package, keep the newest image by GHCR `created_at` in each period:

| Tier | Periods retained |
| --- | --- |
| Daily | Current UTC calendar day and the previous 29 days |
| Monthly | Current UTC calendar month and the previous 11 months |
| Yearly | Current UTC calendar year and the previous four years |

The tiers overlap. An image can satisfy more than one tier. Empty periods add
no images. The tiers select at most 47 snapshots, before safety protections.
Only versions with `latest`, `YYYYMMDD`, or `latest.YYYYMMDD` tags compete for
these time buckets.

Safety protections can retain additional versions:

- **Protected tags:** Keep `latest` and every tag other than `YYYYMMDD` or
  `latest.YYYYMMDD`. Add a tag such as `keep-deployment-2026` to protect a
  deployment digest. One protected tag keeps the whole version and all its tags.
- **Recent changes:** Keep versions created or updated within the last 48 hours.
- **Signing material:** Keep all untagged versions, signatures, attestations, and
  other auxiliary versions. This workflow does not collect orphaned artifacts.
- **Manifest dependencies:** Keep versions referenced by retained indexes or
  artifact subjects, including nested indexes. Read and verify every manifest
  before deleting anything. Missing dependencies or unsupported formats stop the run.

Scheduled runs start in dry-run mode. To operate the workflow:

1. Run **Prune GHCR images** from the Actions tab on `main`, with `dry-run` enabled.
2. Review each job summary and its `ghcr-retention-<image>` JSON artifact. The
   summary shows up to 200 retained versions and 200 deletion candidates. The
   artifact contains the full plan and the IDs of successfully deleted versions.
3. For one manual deletion run, disable `dry-run`.
4. After reviewing the reports, set the repository Actions variable
   `GHCR_PRUNE_ENABLED` to `true` to enable scheduled deletion. Remove the variable
   or set it to `false` to return schedules to dry-run mode.

The workflow uses `GITHUB_TOKEN` with `packages: write`. The repository must
also have **admin** access to each package. Packages published by this
repository's workflow normally grant that access automatically. See GitHub's
[package deletion permissions](https://docs.github.com/en/packages/learn-github-packages/deleting-and-restoring-a-package).
Unpublished or inaccessible packages fail without deletion. The current package
names must exist before a full scheduled run can succeed.

Before deletion, the command checks the package inventory again and checks each
candidate for changed metadata or tags. A detected change stops remaining
deletions. Avoid concurrent publishing or manual retagging during deletion runs;
GitHub does not provide an atomic compare-and-delete operation.

Retention does not preserve every deployed digest. Protect any digest that must
remain downloadable, especially for workstations that update infrequently.
GitHub can refuse deletion of heavily downloaded public versions; the job fails
and its report records any earlier successful deletions.

Run the retention regression checks without registry access:

```bash
python3 -B -m unittest discover -s .github/scripts -p 'test_*.py' -v
actionlint .github/workflows/prune-ghcr.yml
```
