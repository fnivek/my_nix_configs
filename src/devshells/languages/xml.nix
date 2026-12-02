# XML, including ROS URDF and xacro files.
_: {
  helix.languages.language = [
    {
      name = "xml";
      file-types = [
        "xml"
        "xacro"
        "urdf"
      ];
    }
  ];
  vscodeExtensions = [ "redhat.vscode-xml" ];
}
