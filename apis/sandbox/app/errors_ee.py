class SandboxError(Exception):
    code = "error"


class SandboxUnavailable(SandboxError):
    code = "unavailable"


class SandboxLimitReached(SandboxError):
    code = "limit_reached"

    def __init__(self, message: str, limit: str | None = None) -> None:
        super().__init__(message)
        self.limit = limit or self.code


class SandboxStillWaiting(SandboxLimitReached):
    code = "still_waiting"


class UserSandboxBusy(SandboxLimitReached):
    code = "user_busy"


class RunsPerMinuteReached(SandboxLimitReached):
    code = "runs_per_minute"


class WorkspaceRunsReached(SandboxLimitReached):
    code = "workspace_runs"


class DailyTimeReached(SandboxLimitReached):
    code = "workspace_daily_seconds"


class NoSuchSandbox(SandboxError):
    code = "no_such_sandbox"


class PathNotAllowed(SandboxError):
    code = "path_not_allowed"


class FileTooLarge(SandboxError):
    code = "file_too_large"
