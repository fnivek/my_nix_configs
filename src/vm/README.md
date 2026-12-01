# Assistant VM
Runs the assistant in an Ubuntu Server VM (QEMU + cloud-init). Commands come from the repo flake:

```
nix develop github:fnivek/my_nix_configs#vm   # shell with every command below
nix run github:fnivek/my_nix_configs#start-vm
```

| Command | What it does |
|---|---|
| `start-vm` | Downloads and verifies the Ubuntu cloud image once, then boots the VM |
| `assistant-vm` | Opens the assistant in tmux inside the VM, with the portal tunnelled to `127.0.0.1:8081` |
| `vm-ssh` | A shell in the VM, or one command: `vm-ssh uptime` |
| `stop-vm` | Clean ACPI shutdown, `--force` to pull the plug |
| `reset-vm` | Deletes the VM disk (asks first) |

The VM lives in `$VM_DIR`, by default `~/.local/share/assistant-vm` (`$XDG_DATA_HOME/assistant-vm`),
so every command finds it from any folder. Its disk holds the assistant and its memory: never run
`reset-vm` unless you mean it. Set `VM_DIR` to run a second, throwaway VM, with a different
`VM_SSH_PORT` and a small `VM_MEMORY` so it does not starve the first.

### Moving a VM from an old `./.vm` folder
Older versions kept the VM in `./.vm` of the folder you started it from. The commands refuse to run
beside one until it is moved. From that folder:

```
VM_DIR=$PWD/.vm stop-vm                     # clean shutdown first
new=~/.local/share/assistant-vm
mkdir -p ~/.local/share && mv .vm "$new"
# The disk is an overlay that names its base image by absolute path: point it at the new place.
base="$new/noble-server-cloudimg-amd64.img"
nix shell nixpkgs#qemu -c qemu-img rebase -u -F qcow2 -b "$base" "$new/disk.qcow2"
nix shell nixpkgs#qemu -c qemu-img info --backing-chain "$new/disk.qcow2"   # shows the new base
start-vm
```

## Settings
Environment variables read by `start-vm`:

| Variable | Default | Notes |
|---|---|---|
| `VM_MEMORY` | `24576` | MiB, read at every boot |
| `VM_CPUS` | `4` | read at every boot |
| `VM_DISK_SIZE` | `250G` | at every start, grows the disk to this size (never shrinks) |
| `VM_SSH_PORT` | `2222` | host port forwarded to the VM's ssh |
| `UBUNTU_RELEASE` | `noble` | 24.04 LTS |
