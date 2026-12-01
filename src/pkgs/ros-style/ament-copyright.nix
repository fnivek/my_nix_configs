# ROS 2's copyright and license check (ament_copyright), built from ament_lint at the same pinned
# commit as ament_flake8.ini. It needs nothing beyond Python. Update both together.
{
  buildPythonPackage,
  fetchFromGitHub,
  setuptools,
}:
buildPythonPackage {
  pname = "ament-copyright";
  version = "0.21.4";
  pyproject = true;
  src = fetchFromGitHub {
    owner = "ament";
    repo = "ament_lint";
    rev = "4dee501b460ba7a3107c4dd50c3ae5e90c78b359";
    hash = "sha256-YFo1cwiIuq9fleTCWa5N8aDCqtRaE5ed7hwaBX2Dvg8=";
  };
  sourceRoot = "source/ament_copyright";
  build-system = [ setuptools ];
  pythonImportsCheck = [ "ament_copyright" ];
}
