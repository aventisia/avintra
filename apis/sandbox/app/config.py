import os
from dataclasses import dataclass

DEFAULT_RUNTIME = "runsc"
MIN_TOKEN_LENGTH = 24
FORBIDDEN_NETWORKS = {"host", "bridge", "default"}


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    env: str
    api_token: str
    image: str
    runtime: str
    max_live: int
    idle_ttl_s: int
    max_lifetime_s: int
    cgroup_parent: str
    network: str
    proxy_url: str
    audit_dir: str
    docker_host: str
    max_output_bytes: int = 64 * 1024
    max_file_bytes: int = 10 * 1024 * 1024
    max_code_bytes: int = 200_000
    max_timeout_s: int = 120
    max_output_files: int = 50
    audit_code_bytes: int = 20_000
    max_per_user: int = 1

    @property
    def is_production(self) -> bool:
        return self.env.lower() == "production"

    @property
    def uses_proxy(self) -> bool:
        return self.network != "none"


def read_local_env_file(path: str = ".env.local") -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                name, separator, value = line.strip().partition("=")
                if separator and name and not name.startswith("#"):
                    values[name.strip()] = value.strip().strip("'\"")
    except FileNotFoundError:
        pass
    return values


def load_settings(environ: dict[str, str] | None = None) -> Settings:
    source = os.environ if environ is None else environ
    if environ is None and source.get("ENV", "local") == "local":
        source = {**source, **read_local_env_file()}

    def read(name: str, default: str = "") -> str:
        return (source.get(name) or default).strip()

    settings = Settings(
        env=read("ENV", "local"),
        api_token=read("SANDBOX_API_TOKEN"),
        image=read("SANDBOX_IMAGE", "avintra-sandbox:dev"),
        runtime=read("SANDBOX_RUNTIME", DEFAULT_RUNTIME),
        max_live=int(read("SANDBOX_MAX_LIVE", "2")),
        max_per_user=int(read("SANDBOX_MAX_PER_USER", "1")),
        idle_ttl_s=int(read("SANDBOX_IDLE_TTL_S", "600")),
        max_lifetime_s=int(read("SANDBOX_MAX_LIFETIME_S", "14400")),
        cgroup_parent=(source["SANDBOX_CGROUP_PARENT"] if "SANDBOX_CGROUP_PARENT" in source else "avintra-sandbox.slice").strip(),
        network=read("SANDBOX_NETWORK", "none"),
        proxy_url=read("SANDBOX_PROXY_URL"),
        audit_dir=read("SANDBOX_AUDIT_DIR", "/logs"),
        docker_host=read("SANDBOX_DOCKER_HOST", "unix:///var/run/docker.sock"),
    )
    validate_settings(settings)
    return settings


def validate_settings(settings: Settings) -> None:
    if len(settings.api_token) < MIN_TOKEN_LENGTH or "GENERATED_BY_INITIAL_SETUP" in settings.api_token:
        raise ConfigError("SANDBOX_API_TOKEN must be a generated secret of at least 24 characters")
    if settings.runtime != DEFAULT_RUNTIME and settings.is_production:
        raise ConfigError(f"SANDBOX_RUNTIME must be {DEFAULT_RUNTIME} when ENV=production, not {settings.runtime}")
    if settings.max_live < 1 or settings.max_per_user < 1:
        raise ConfigError("SANDBOX_MAX_LIVE and SANDBOX_MAX_PER_USER must be at least 1")
    if settings.is_production and (settings.network in FORBIDDEN_NETWORKS or settings.network.startswith("container:")):
        raise ConfigError(f"SANDBOX_NETWORK must not be {settings.network}: sandboxes would share a host or default network")
    if settings.uses_proxy and not settings.proxy_url:
        raise ConfigError("SANDBOX_PROXY_URL is required when SANDBOX_NETWORK is not none")
