"""Per-pass CPU quota is optional and reaches rendered systemd services."""

import pytest
from conftest import cli_json, run_cli


def configure(setup, value=""):
    setup.write(
        f"""[[class]]
        name = "scratch"
        kind = "owner-root"
        roots = ["tmp"]
        [[pass]]
        name = "fast"
        classes = ["scratch"]
        every_seconds = 300
        {value}
        """
    )


def test_render_linux_applies_only_configured_quota(setup, capsys, home):
    configure(setup, "cpu_quota_percent = 250")
    code, units = cli_json(
        capsys, "schedule", "render", "--platform", "linux", "--config", str(setup.file)
    )
    assert code == 0
    assert "CPUQuota=250%\n" in units["host-hygiene-fast.service"]
    configure(setup)
    code, units = cli_json(
        capsys, "schedule", "render", "--platform", "linux", "--config", str(setup.file)
    )
    assert code == 0
    assert "CPUQuota=" not in units["host-hygiene-fast.service"]


@pytest.mark.parametrize("value", ["0", "-1", '"50"', "true", "1.5"])
def test_config_rejects_invalid_quota(setup, capsys, value):
    configure(setup, f"cpu_quota_percent = {value}")
    code, _, error = run_cli(capsys, "config", "check", "--config", str(setup.file))
    assert code == 2
    assert "cpu_quota_percent must be a positive integer" in error
