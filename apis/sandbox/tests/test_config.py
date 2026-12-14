import pytest

from app.config import ConfigError, load_settings, read_local_env_file

TOKEN = "t" * 40


def test_local_env_file_values_are_read(tmp_path):
    path = tmp_path / ".env.local"
    path.write_text("# comment\nSANDBOX_API_TOKEN='abc'\nSANDBOX_RUNTIME=runc\n\nbroken\n")
    assert read_local_env_file(str(path)) == {"SANDBOX_API_TOKEN": "abc", "SANDBOX_RUNTIME": "runc"}


def test_missing_local_env_file_is_empty(tmp_path):
    assert read_local_env_file(str(tmp_path / "none")) == {}


def test_empty_cgroup_parent_is_kept_and_unset_gets_the_default():
    assert load_settings({"ENV": "local", "SANDBOX_API_TOKEN": TOKEN, "SANDBOX_CGROUP_PARENT": ""}).cgroup_parent == ""
    assert load_settings({"ENV": "local", "SANDBOX_API_TOKEN": TOKEN}).cgroup_parent == "avintra-sandbox.slice"


def test_idle_time_defaults_to_three_minutes_and_stays_a_setting():
    assert load_settings({"ENV": "local", "SANDBOX_API_TOKEN": TOKEN}).idle_ttl_s == 180
    assert load_settings({"ENV": "local", "SANDBOX_API_TOKEN": TOKEN, "SANDBOX_IDLE_TTL_S": "900"}).idle_ttl_s == 900


def test_production_refuses_runc():
    with pytest.raises(ConfigError):
        load_settings({"ENV": "production", "SANDBOX_API_TOKEN": TOKEN, "SANDBOX_RUNTIME": "runc"})


@pytest.mark.parametrize("network", ["host", "bridge", "default", "container:abc"])
def test_production_refuses_a_shared_network(network):
    with pytest.raises(ConfigError):
        load_settings(
            {"ENV": "production", "SANDBOX_API_TOKEN": TOKEN, "SANDBOX_NETWORK": network, "SANDBOX_PROXY_URL": "http://p:3128"}
        )


def test_placeholder_token_is_refused():
    with pytest.raises(ConfigError):
        load_settings({"ENV": "local", "SANDBOX_API_TOKEN": "__GENERATED_BY_INITIAL_SETUP__" * 2})
