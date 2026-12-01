# The assistant VM commands (src/vm) on PATH, on hosts with hostSettings.hostsAssistantVm.
{
  lib,
  config,
  inputs,
  pkgs,
  ...
}:
let
  vm = inputs.self.packages.${pkgs.stdenv.hostPlatform.system};
in
{
  home.packages = lib.optionals config.hostSettings.hostsAssistantVm [
    vm.start-vm
    vm.stop-vm
    vm.assistant-vm
    vm.vm-ssh
    vm.reset-vm
  ];
}
