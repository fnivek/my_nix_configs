# The daemon end to end in a NixOS VM: the module, an X session locked by i3lock, and keys pressed
# through QEMU's own keyboard. Slow (it boots a VM) and needs KVM, so it is not in the flake's
# `checks`: `task test-vm` and the test-vm CI job run it.
{ pkgs, inputs }:
{
  lockscreen-power-keys-vm = pkgs.testers.runNixOSTest {
    name = "lockscreen-power-keys";
    node.specialArgs = { inherit inputs; };

    nodes.machine =
      { pkgs, modulesPath, ... }:
      {
        imports = [
          "${modulesPath}/../tests/common/user-account.nix"
          "${modulesPath}/../tests/common/x11.nix"
          ../../modules/lockscreen-power-keys.nix
        ];
        # The desktop is alice's, as on a real host (the test default is root).
        test-support.displayManager.auto.user = "alice";
        virtualisation.cores = 2;
        programs.i3lock.enable = true;
        # The test driver loses its guest shell across a real S3 sleep. logind still runs the whole
        # suspend (polkit, "The system will suspend now!"), only the kernel's sleep is skipped.
        systemd.services.systemd-suspend.serviceConfig.ExecStart = [
          ""
          "${pkgs.coreutils}/bin/true"
        ];
        boot.kernelModules = [ "uinput" ];
        environment.systemPackages = [
          # Makes a software keyboard and types the chord on it.
          (pkgs.writers.writePython3Bin "type-chord-in-software"
            { libraries = [ pkgs.python3Packages.evdev ]; }
            ''
              import time
              from evdev import UInput, ecodes as e

              keys = [e.KEY_LEFTMETA, e.KEY_Z, e.KEY_S]
              with UInput({e.EV_KEY: keys}, name="injected keyboard") as ui:
                  time.sleep(5)  # the daemon rescans every 2 s
                  for key in keys:
                      ui.write(e.EV_KEY, key, 1)
                      ui.syn()
                  for key in reversed(keys):
                      ui.write(e.EV_KEY, key, 0)
                      ui.syn()
                  time.sleep(1)
            ''
          )
        ];
      };

    testScript = ''
      import time

      def chord(key):
          machine.send_key("meta_l-z")
          time.sleep(0.5)
          machine.send_key(key)

      def lock():
          machine.wait_for_file("/home/alice/.Xauthority")
          machine.succeed("su - alice -c 'DISPLAY=:0 i3lock -c 222222 </dev/null >/dev/null 2>&1'")
          machine.wait_until_succeeds("pgrep -u alice -x i3lock")

      daemon_log = "journalctl -b -u lockscreen-power-keys"
      suspends = "journalctl -b -u systemd-logind | grep -c 'The system will suspend now' || true"

      machine.start()
      machine.wait_for_x()
      machine.wait_until_succeeds(f"{daemon_log} | grep -q 'Watching keyboard'")

      with subtest("the daemon is not root, has no capabilities and no network"):
          pid = machine.succeed("systemctl show -p MainPID --value lockscreen-power-keys").strip()
          machine.succeed(f"test $(stat -c %U /proc/{pid}) = lockscreen-power-keys")
          machine.succeed(f"grep -Eq '^CapEff:\\s+0+$' /proc/{pid}/status")
          links = machine.succeed(f"nsenter -t {pid} -n ip -o link").strip().splitlines()
          assert len(links) == 1 and ": lo:" in links[0], links

      with subtest("unlocked, the keys are left to i3"):
          chord("s")
          time.sleep(3)
          machine.fail(f"{daemon_log} | grep -q 'Lock screen keys'")
          assert machine.succeed(suspends).strip() == "0"

      lock()

      with subtest("a software keyboard cannot press the keys"):
          machine.succeed("type-chord-in-software")
          machine.succeed(f"{daemon_log} | grep -q 'Ignoring software input device'")
          time.sleep(2)
          machine.fail(f"{daemon_log} | grep -q 'Lock screen keys'")
          assert machine.succeed(suspends).strip() == "0"

      with subtest("locked: Super+Z then s suspends"):
          chord("s")
          machine.wait_until_succeeds(f"{daemon_log} | grep -q 'Lock screen keys: suspend'")
          machine.wait_until_succeeds(f"[ $({suspends}) -ge 1 ]")
          machine.fail(f"{daemon_log} | grep -q 'failed'")

      with subtest("reboot is allowed to the daemon, and nothing more"):
          # A real reboot would boot the VM a second time. The keys reaching "reboot" are covered
          # by the unit tests, so here it is enough that logind's polkit check passes for the
          # daemon, and that the rule stays narrow.
          pid = machine.succeed("systemctl show -p MainPID --value lockscreen-power-keys").strip()
          for action in ["reboot", "reboot-multiple-sessions"]:
              machine.succeed(f"pkcheck --action-id org.freedesktop.login1.{action} --process {pid}")
          for action in ["reboot-ignore-inhibit", "power-off-ignore-inhibit", "hibernate"]:
              machine.fail(f"pkcheck --action-id org.freedesktop.login1.{action} --process {pid}")

      with subtest("no key is ever logged"):
          logs = machine.succeed("journalctl -u lockscreen-power-keys -o cat")
          print(logs)
          assert "KEY_" not in logs

      with subtest("locked: Super+Z then Shift+s powers off"):
          machine.succeed("pgrep -u alice -x i3lock")
          chord("shift-s")
          machine.wait_for_shutdown()
    '';
  };
}
