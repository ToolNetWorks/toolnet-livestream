from __future__ import annotations


class ToolNetError(Exception):
    status_code = 400
    code = "toolnet_error"

    def __init__(self, message: str, *, status_code: int | None = None, code: str | None = None) -> None:
        super().__init__(message)
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code


class ValidationError(ToolNetError):
    status_code = 422
    code = "validation_error"


class SecurityError(ToolNetError):
    status_code = 403
    code = "security_error"


class SourceError(ToolNetError):
    status_code = 422
    code = "source_error"


class DestinationError(ToolNetError):
    status_code = 422
    code = "destination_error"


class BusyError(ToolNetError):
    status_code = 409
    code = "busy"


class AuthenticationError(ToolNetError):
    status_code = 401
    code = "authentication_required"


class NotReadyError(ToolNetError):
    status_code = 503
    code = "not_ready"


class CommandTimeout(ToolNetError):
    status_code = 504
    code = "command_timeout"


class StreamStopped(Exception):
    pass
