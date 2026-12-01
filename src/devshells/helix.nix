# Helix defaults every shell starts from. Languages add their own settings (languages/), and a shell
# can override anything with its `helix` argument.
{
  config = {
    theme = "catppuccin_mocha";
    editor = {
      line-number = "relative";
      rulers = [ 101 ];
      lsp.display-messages = true;
      file-picker.hidden = false;
    };
  };
}
