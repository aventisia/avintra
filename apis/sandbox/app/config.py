import os
from dataclasses import dataclass

DEFAULT_RUNTIME = "runsc"
MIN_TOKEN_LENGTH = 24
# IMPORTANT NOTE: LLM Pipeline allows this long on top of a run's own time before it gives up on the reply.
MAX_QUEUE_WAIT_S = 30
MAX_AUTOMATION_QUEUE_WAIT_S = 300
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
    docker_host: str
    max_output_bytes: int = 64 * 1024
    max_file_bytes: int = 10 * 1024 * 1024
    max_code_bytes: int = 200_000
    max_inputs_bytes: int = 1024 * 1024
    max_result_bytes: int = 256 * 1024
    max_timeout_s: int = 120
    max_output_files: int = 50
    audit_code_bytes: int = 20_000
    max_running: int = 4
    queue_wait_s: int = 15
    runs_per_minute: int = 10
    workspace_max_running: int = 3
    workspace_daily_seconds: int = 14400
    memory_reserve_mb: int = 1024
    automation_max_running: int = 2
    automation_workspace_max_running: int = 1
    automation_workspace_daily_seconds: int = 14400
    automation_queue_wait_s: int = 120
    kept_idle_ttl_s: int = 600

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
        max_live=int(read("SANDBOX_MAX_LIVE", "12")),
        max_running=int(read("SANDBOX_MAX_RUNNING", "4")),
        queue_wait_s=int(read("SANDBOX_QUEUE_WAIT_S", "15")),
        runs_per_minute=int(read("SANDBOX_RUNS_PER_MINUTE", "10")),
        workspace_max_running=int(read("SANDBOX_WORKSPACE_MAX_RUNNING", "3")),
        workspace_daily_seconds=int(read("SANDBOX_WORKSPACE_DAILY_SECONDS", "14400")),
        memory_reserve_mb=int(read("SANDBOX_MEMORY_RESERVE_MB", "1024")),
        automation_max_running=int(read("SANDBOX_AUTOMATION_MAX_RUNNING", "2")),
        automation_workspace_max_running=int(read("SANDBOX_AUTOMATION_WORKSPACE_MAX_RUNNING", "1")),
        automation_workspace_daily_seconds=int(read("SANDBOX_AUTOMATION_WORKSPACE_DAILY_SECONDS", "14400")),
        automation_queue_wait_s=int(read("SANDBOX_AUTOMATION_QUEUE_WAIT_S", "120")),
        idle_ttl_s=int(read("SANDBOX_IDLE_TTL_S", "180")),
        kept_idle_ttl_s=int(read("SANDBOX_KEPT_IDLE_TTL_S", "600")),
        max_lifetime_s=int(read("SANDBOX_MAX_LIFETIME_S", "14400")),
        cgroup_parent=(source["SANDBOX_CGROUP_PARENT"] if "SANDBOX_CGROUP_PARENT" in source else "avintra-sandbox.slice").strip(),
        network=read("SANDBOX_NETWORK", "none"),
        proxy_url=read("SANDBOX_PROXY_URL"),
        docker_host=read("SANDBOX_DOCKER_HOST", "unix:///var/run/docker.sock"),
    )
    validate_settings(settings)
    return settings


def validate_settings(settings: Settings) -> None:
    if len(settings.api_token) < MIN_TOKEN_LENGTH or "GENERATED_BY_INITIAL_SETUP" in settings.api_token:
        raise ConfigError("SANDBOX_API_TOKEN must be a generated secret of at least 24 characters")
    if settings.runtime != DEFAULT_RUNTIME and settings.is_production:
        raise ConfigError(f"SANDBOX_RUNTIME must be {DEFAULT_RUNTIME} when ENV=production, not {settings.runtime}")
    at_least_one = {
        "SANDBOX_MAX_LIVE": settings.max_live,
        "SANDBOX_MAX_RUNNING": settings.max_running,
        "SANDBOX_RUNS_PER_MINUTE": settings.runs_per_minute,
        "SANDBOX_WORKSPACE_MAX_RUNNING": settings.workspace_max_running,
        "SANDBOX_WORKSPACE_DAILY_SECONDS": settings.workspace_daily_seconds,
        "SANDBOX_AUTOMATION_MAX_RUNNING": settings.automation_max_running,
        "SANDBOX_AUTOMATION_WORKSPACE_MAX_RUNNING": settings.automation_workspace_max_running,
        "SANDBOX_AUTOMATION_WORKSPACE_DAILY_SECONDS": settings.automation_workspace_daily_seconds,
    }
    for name, value in at_least_one.items():
        if value < 1:
            raise ConfigError(f"{name} must be at least 1")
    if not 0 <= settings.queue_wait_s <= MAX_QUEUE_WAIT_S:
        raise ConfigError(f"SANDBOX_QUEUE_WAIT_S must be between 0 and {MAX_QUEUE_WAIT_S}")
    if not 0 <= settings.automation_queue_wait_s <= MAX_AUTOMATION_QUEUE_WAIT_S:
        raise ConfigError(f"SANDBOX_AUTOMATION_QUEUE_WAIT_S must be between 0 and {MAX_AUTOMATION_QUEUE_WAIT_S}")
    if settings.memory_reserve_mb < 0:
        raise ConfigError("SANDBOX_MEMORY_RESERVE_MB must not be negative")
    if settings.is_production and (settings.network in FORBIDDEN_NETWORKS or settings.network.startswith("container:")):
        raise ConfigError(f"SANDBOX_NETWORK must not be {settings.network}: sandboxes would share a host or default network")
    if settings.uses_proxy and not settings.proxy_url:
        raise ConfigError("SANDBOX_PROXY_URL is required when SANDBOX_NETWORK is not none")
