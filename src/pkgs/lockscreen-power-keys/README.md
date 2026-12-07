# lockscreen-power-keys

While the screen is locked, the i3 system keys still work: **Super+Z**, then **r** reboots,
**s** suspends and **Shift+s** powers off. No password, no monitor needed.

i3lock takes the X keyboard, so i3's own `Super+Z` mode cannot see keys while the screen is
locked. This daemon reads the keyboards from the kernel (evdev) instead, below X.

## When it acts

Only when nobody is using the seat unlocked. It asks logind about the active session on `seat0`
and counts it as locked when:

- there is no active session, or it is a greeter or lock screen (the login screen), or
- logind's `LockedHint` is set, or
- a screen locker (`i3lock`, or each `--locker`) runs as the session's user.

Unlocked, it does nothing, and i3's system mode handles the keys as before. The lock check runs
when `Super+Z` is pressed, so i3's own `s` binding (which starts i3lock, then suspends) never
suspends twice.

Super+Z then any other key, or nothing within 5 seconds, cancels. The keys also reach i3lock as
typed characters, so after waking press Escape (clears i3lock's input) before the password.

## Security

What it adds is what the power button already allows: someone at the keyboard can suspend,
reboot or power off. Nothing else.

- Runs as its own system user in the `input` group, not root. A polkit rule lets that user, and
  only that user, ask logind to suspend, reboot or power off. No other privilege.
- Ignores keyboards made by software (uinput, `/sys/devices/virtual/input`), so a program cannot
  press the keys. Bluetooth keyboards (uhid) still work.
- Reads every keystroke (it has to, to see the chord) and keeps none: key codes are never logged
  or stored. Only the chord's actions and device names reach the journal.
- No network (`PrivateNetwork`), no writable file system, no capabilities, and a system call filter
  (see `src/modules/lockscreen-power-keys.nix`).
- A logind block inhibitor still stops it, as with i3's own keys.

## Setup

NixOS hosts import `src/modules/lockscreen-power-keys.nix`. It needs system-level access (the
service, the user, the polkit rule), so home-manager-only hosts cannot use it.

## Usage

```
lockscreen-power-keys [--locker NAME]... [--seat seat0] [--timeout 5]
```

`journalctl -u lockscreen-power-keys` shows the keyboards it watches and every action.

## Development

`task lockscreen-power-keys:check` runs lint, types and the unit tests in seconds. They are also
part of the package build, so `task check` and CI run them.

The NixOS VM test (`src/pkgs/lockscreen-power-keys/tests.nix`) boots a VM, locks a real X session
with i3lock and presses the keys through QEMU's keyboard: suspend and power off for real, reboot
through logind's polkit check. It takes minutes and needs KVM, so it runs apart from the quick
checks: `task test-vm` locally, and the test-vm CI job.
