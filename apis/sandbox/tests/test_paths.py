import pytest

from app.docker_runtime_ee import normalize_workspace_path
from app.errors_ee import PathNotAllowed


@pytest.mark.parametrize(
    "given, expected",
    [
        ("outputs/chart.png", "/workspace/outputs/chart.png"),
        ("/workspace/inputs/a.json", "/workspace/inputs/a.json"),
        ("/workspace/outputs//nested/./x.csv", "/workspace/outputs/nested/x.csv"),
    ],
)
def test_accepts_paths_inside_workspace(given, expected):
    assert normalize_workspace_path(given) == expected


@pytest.mark.parametrize(
    "bad",
    ["", "/etc/passwd", "../etc/passwd", "outputs/../../etc/passwd", "/workspace/../etc", "/workspace", "/workspacefoo/x",
     "a\x00b", "a\\b", "/workspace/.run/1.py", "x" * 600, "/proc/1/environ", "/tmp/x"],
)
def test_rejects_paths_outside_workspace(bad):
    with pytest.raises(PathNotAllowed):
        normalize_workspace_path(bad)
