# Kevin's System Config
This repo contains all of my configurations for all of the things I do.

## Layout
| Path | Holds |
|---|---|
| `flake.nix` | Entry point: every host, package and dev shell |
| `src/hosts/<host>/` | One machine. NixOS hosts have `default.nix`, every host has `settings.nix` |
| `src/hosts/host-settings.nix` | The per-host switches that `settings.nix` sets |
| `src/modules/` | Home-manager modules shared by every host |
| `src/pkgs/` | Packages built from this repo, one folder each. `python-package.nix` is the Python standard |
| `src/pkgs/i3-scripts/` | i3 helper scripts (workspace sets, focus history), see its README |
| `src/pkgs/mk-kev-dev/` | `mk-kev-dev`: set up a new project's dev shell (`.envrc`, a new shell), see its README |
| `src/devshells/` | Every dev shell (`kev-dev`, per package, devcontainers), built by `mkKevShell`, see its README |
| `src/vm/` | Commands to run the assistant in a VM, e.g. `nix run github:fnivek/my_nix_configs#start-vm`, see its README |

Adding work: follow [CONTRIBUTING.md](CONTRIBUTING.md) (package layout, the Python standard, tests,
tasks, branches and PRs).

## Common tasks
`task` or `task --list` shows every task, and `task --summary <task>` its details and usage.
The everyday ones:

| Task | Does |
|---|---|
| `task switch` | Build and activate this machine's config |
| `task build-all` | Build every host, as CI does |
| `task check` | Evaluate every host and build every package and dev shell, as CI does |
| `task test-i3` | Run the i3 scripts' regression tests in a virtual display, as CI does |
| `task lint` | Check formatting and static analysis of Nix, Python, shell scripts and workflows, as CI does |
| `task format` | Fix formatting |
| `task <package>:check` | Lint, types and tests of one Python package, e.g. `task i3-scripts:check` |

Every three days CI updates flake.lock, runs every check on it, and merges it into main when all
pass (`.github/workflows/update.yml`). A run that fails leaves main as it was.

## TODO
* [ ] Check that `targets.genericLinux.enable = true;` for homeManager configurations, does not break anything that isn't generic linux such as NixOS.
* [ ] Make a script for one time setup
* [ ] Use nix develop --command for tasks and ci for locked versions of the tools
* [x] Setup dev shell templates for python, cpp, c, shell, nix, and other dev environments
* [x] Merge i3 scripts into this repo
* [ ] Consider using std
* [ ] Setup a ci/cd pipeline
  * [x] Setup weekly auto updates
* [ ] Figure out why i3 status bar has sigmas instead of my pretty format on WKS62
* [ ] Consolidate the apparmour chatgpt section of the readme
* [ ] Switch to flake parts
* [ ] Allow systems to use custom home.nix files

## License

Apache-2.0, see [LICENSE](LICENSE). Source files carry the header, and the build checks it
([CONTRIBUTING.md](CONTRIBUTING.md#ros-2-style)).

## Packages
Tools built from this repo live in `src/pkgs/`, each with its own README.
* `gh-todoist-sync`: GitHub Enterprise issues and PRs into Todoist, on the MSS01 hosts. See
  `src/pkgs/gh-todoist-sync/README.md` for its one time setup.

## One time setup
### Standalone Home Manager
* Install nix and git
* Clone the configuration repository
* task switch
* run the setup for gpu script in the warning message (comes from `targets.genericLinux.enable = true;`)
* Add a .Desktop file in `/usr/share/xsessions/home-manager-i3.desktop`
```
[Desktop Entry]
Name=Home Manager i3
Comment=i3 session managed by Home Manager
Exec=/etc/X11/Xsession
TryExec=/etc/X11/Xsession
Type=Application
DesktopNames=i3
```
* Set zsh as the default shell
```bash
export zp=$(which zsh)
echo $zp | sudo tee -a /etc/shells
sudo chsh -s "$zp" "$USER"
```
* reboot
* [Install Docker](https://docs.docker.com/engine/install/ubuntu/)
  * Docker requires root privleges and home-manager doesn't have that.
* If it has an Nvidia gpu [Install nvidia container toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)
* On the MSS01 hosts, install the Saleae Logic 2 udev rules so it can reach the analyzer over USB
  (root again). Repeat after a Logic 2 update changes the rules.
```bash
rules=$(dirname "$(which saleae-logic-2)")/../etc/udev/rules.d/99-SaleaeLogic.rules
sudo install -m644 "$rules" /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

## Potential future issues

## Apparmour chatgpt
### Apparmour blocks my electron apps
Yeah, this one’s not really a “home-manager on Ubuntu” bug, it’s **Ubuntu 24.04 being extra paranoid** and your Nix binaries tripping over it.

Short version:

* Ubuntu 24.04 added **AppArmor restrictions on unprivileged user namespaces**.([Ubuntu Community Hub][1])
* Chromium/Electron apps (Chrome, Obsidian, etc.) **use user namespaces and the chrome-sandbox helper**.
* Ubuntu ships AppArmor profiles for *their* Chrome/Discord/etc, but **your Nix binaries in `/nix/store/...` don’t have those profiles**, so they get blocked and abort with the SUID sandbox error.([GitHub][2])
* Home-manager is user-level only; it **cannot** fix this by itself – you have to adjust the host OS (sysctl or AppArmor).

You’ve basically got three realistic options. I’ll show you the clean ones and the tradeoffs.

---

### Option A – Easiest: turn off the new restriction globally

This makes Ubuntu behave like pre-24.04 for user namespaces. Good for a **dev laptop you control**, less ideal for high-paranoia environments.

1. Check the current values:

```bash
sysctl kernel.unprivileged_userns_clone
sysctl kernel.apparmor_restrict_unprivileged_userns
```

On 24.04, you’ll usually see:

* `kernel.unprivileged_userns_clone = 1`
* `kernel.apparmor_restrict_unprivileged_userns = 1`

2. Temporarily disable the AppArmor restriction (for testing):

```bash
sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
```

Now try your Nix chrome/obsidian again. They should start.

3. Make it **persistent** across reboots by dropping a sysctl file, as Ubuntu’s own release notes suggest:([Ubuntu Community Hub][1])

```bash
echo 'kernel.apparmor_restrict_unprivileged_userns = 0' |
  sudo tee /etc/sysctl.d/60-apparmor-namespace.conf

# apply without reboot (still reboot later for good measure)
sudo sysctl -p /etc/sysctl.d/60-apparmor-namespace.conf
```

Security tradeoff:

* You’re re-enabling full unprivileged user namespaces globally, which brings back some kernel exploit surface that Ubuntu was trying to reduce. That’s the same tradeoff as pre-24.04 systems – totally reasonable on a dev laptop if you’re comfortable with it.

No changes to your flake/home-manager setup needed; your Nix Chrome/Obsidian should just work again.

---

### Option B – More targeted: AppArmor profile per Nix app

If you want to **keep** Ubuntu’s stricter defaults but still run specific Nix apps (like Nix-Obsidian, Nix-Chrome), you can add an AppArmor profile that:

* Marks the binary as effectively “unconfined”
* Explicitly allows `userns` for it

This is exactly what the Ubuntu release notes suggest for Google Chrome; here’s their template:([Ubuntu Community Hub][1])

```apparmor
abi <abi/4.0>,

include <tunables/global>

profile chrome-unconfined /opt/google/chrome/chrome flags=(unconfined) {
  userns,

  include if exists <local/chrome>
}
```

For a Nix app, adapt that:

1. Find the real Nix store path of the binary, e.g. for Obsidian:

```bash
readlink -f "$(which obsidian)"
# e.g. /nix/store/xyz...-obsidian-1.6.7/bin/obsidian
```

2. Create an AppArmor profile, e.g. `/etc/apparmor.d/nix-obsidian`:

```bash
sudo nano /etc/apparmor.d/nix-obsidian
```

Put something like:

```apparmor
abi <abi/4.0>,

include <tunables/global>

profile nix-obsidian /nix/store/*-obsidian-*/**/* flags=(unconfined) {
  userns,

  # site-specific additions
  include if exists <local/nix-obsidian>
}
```

3. Load it and reload AppArmor:

```bash
sudo apparmor_parser -r /etc/apparmor.d/nix-obsidian
sudo systemctl reload apparmor
```

Then try `obsidian` again.

You can do the same for any other Nix app that’s complaining about `chrome-sandbox` (Nix Chrome, VSCodium, etc.).

⚠️ **Security note**: using wildcards like `/*-obsidian-*/**/*` means *any* Nix derivation matching that pattern gets those permissions. On a single-user dev machine that’s probably fine; on a multi-user system you’d want to be more precise (no wildcards, update the profile when the store path changes). This tradeoff is exactly what folks in that GitHub thread were debating.([GitHub][2])

Again, this is all **outside** home-manager; HM can’t write `/etc/apparmor.d` for you on Ubuntu.

---

### Option C – Use distro Chrome/Obsidian, Nix for everything else

One very pragmatic split:

* Install **Chrome, Slack, etc. from Ubuntu or vendor .deb** (they already ship appropriate AppArmor profiles for `/opt/google/chrome/...` etc. and are tested on 24.04).([Ubuntu Community Hub][1])
* Use Nix/Home-manager for basically everything else (CLI tools, i3, dev envs, etc.).

This avoids you having to maintain AppArmor profiles for every Electron thing in the Nix store.

You *can* still keep Nix versions of some apps if you really want, and just apply Option A or B for those specific cases.

---

### Where home-manager fits in (and where it doesn’t)

Home-manager on Ubuntu **cannot**:

* Change `kernel.apparmor_restrict_unprivileged_userns`
* Install AppArmor profiles into `/etc/apparmor.d` by itself

So the answer to “how do I set up my flake-based HM config so Chrome/Obsidian work?” is honestly:

> You don’t do it *in* the flake; you fix the host OS once (Option A or B), and then your existing HM config and Nix packages start working again.

Once you pick:

* **A** (global sysctl) → you’re done after the /etc/sysctl.d file and reboot.
* **B** (per-app AppArmor) → add the `/etc/apparmor.d/nix-…` profiles and reload AppArmor.
* **C** (use distro Chrome/Electron) → install via apt/vendor .deb and let Ubuntu handle the sandboxing; keep Nix for the rest.

If you tell me which way you want to lean (global flip vs per-app profiles vs “just use vendor Chrome”), I can give you a little ready-to-paste checklist tailored to your exact Nix/HM layout.

[1]: https://discourse.ubuntu.com/t/ubuntu-24-04-lts-noble-numbat-release-notes/39890 "Ubuntu 24.04 LTS (Noble Numbat) Release Notes - Release - Ubuntu Community Hub"
[2]: https://github.com/NixOS/nixpkgs/issues/308128?utm_source=chatgpt.com "Obsidian fails to start with The SUID sandbox helper binary ..."

