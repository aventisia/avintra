class SandboxError(Exception):
    code = "error"


class SandboxUnavailable(SandboxError):
    code = "unavailable"


class SandboxLimitReached(SandboxError):
    code = "limit_reached"


class NoSuchSandbox(SandboxError):
    code = "no_such_sandbox"


class PathNotAllowed(SandboxError):
    code = "path_not_allowed"


class FileTooLarge(SandboxError):
    code = "file_too_large"
