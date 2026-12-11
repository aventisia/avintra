import pytest

from app.config import ConfigError, load_settings, validate_settings
from app.docker_runtime_ee import KEEPER_USER, build_container_args
from tests.conftest import make_settings


def test_container_is_locked_down():
    config = build_container_args(make_settings())
    host = config["HostConfig"]
    assert host["Runtime"] == "runsc"
    assert host["ReadonlyRootfs"] is True
    assert host["NetworkMode"] == "none" and config["NetworkDisabled"] is True
    assert host["CapDrop"] == ["ALL"]
    assert host["SecurityOpt"] == ["no-new-privileges"]
    assert host["Privileged"] is False
    assert host["Memory"] == host["MemorySwap"] == 1024**3
    assert host["PidsLimit"] == 256 and host["NanoCpus"] == 1_000_000_000
    assert host["Init"] is True
    assert host["CgroupParent"] == "avintra-sandbox.slice"
    assert "Binds" not in host and "Devices" not in host and "PortBindings" not in host
    assert config["User"] == KEEPER_USER


def test_tmpfs_mounts_are_sized_and_workspace_is_private():
    tmpfs = build_container_args(make_settings())["HostConfig"]["Tmpfs"]
    assert "noexec" in tmpfs["/tmp"] and "size=128m" in tmpfs["/tmp"]
    assert "size=256m" in tmpfs["/workspace"] and "mode=0700" in tmpfs["/workspace"] and "uid=10001" in tmpfs["/workspace"]


def test_environment_holds_no_secrets():
    env = build_container_args(make_settings(api_token="s3cr3t-token-value-0123456789"))["Env"]
    joined = "\n".join(env)
    assert "s3cr3t" not in joined
    assert not any(name in joined for name in ("TOKEN", "KEY", "SECRET", "PASSWORD", "JWT"))
    assert "HTTP_PROXY" not in joined


def test_proxy_network_adds_proxy_environment_only_then():
    config = build_container_args(make_settings(network="sandbox-net", proxy_url="http://sandbox-egress:3128"))
    assert config["HostConfig"]["NetworkMode"] == "sandbox-net" and config["NetworkDisabled"] is False
    assert "HTTPS_PROXY=http://sandbox-egress:3128" in config["Env"]
    assert "Dns" not in config["HostConfig"]


def test_image_and_labels_are_fixed():
    config = build_container_args(make_settings())
    assert config["Image"] == "avintra-sandbox:test"
    assert config["Labels"]["avintra.sandbox"] == "1"


def test_production_refuses_the_default_runtime():
    with pytest.raises(ConfigError):
        validate_settings(make_settings(env="production", runtime="runc"))
    validate_settings(make_settings(env="production", runtime="runsc"))
    validate_settings(make_settings(env="local", runtime="runc"))


def test_token_must_be_generated():
    with pytest.raises(ConfigError):
        validate_settings(make_settings(api_token="short"))
    with pytest.raises(ConfigError):
        validate_settings(make_settings(api_token="__GENERATED_BY_INITIAL_SETUP__"))


def test_load_settings_reads_environment():
    settings = load_settings({"SANDBOX_API_TOKEN": "x" * 30, "SANDBOX_MAX_LIVE": "3", "ENV": "production"})
    assert settings.max_live == 3 and settings.is_production and settings.runtime == "runsc"
