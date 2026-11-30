class AssistantError(Exception):
    """Base class for safe, expected Aether failures."""


class AssistantNotEnabled(AssistantError):
    pass


class AssistantNotReady(AssistantError):
    pass


class ProviderUnavailable(AssistantError):
    pass


class ProviderFailure(ProviderUnavailable):
    """Safe base for classified, user-displayable provider failures."""


class ProviderTimeout(ProviderFailure):
    pass


class ProviderConnectionFailure(ProviderFailure):
    pass


class ProviderAuthenticationFailure(ProviderFailure):
    pass


class ProviderRateLimited(ProviderFailure):
    def __init__(self, message: str, *, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class ProviderServerUnavailable(ProviderFailure):
    pass


class ProviderInvalidResponse(ProviderFailure):
    pass


class ProviderInvalidToolCall(ProviderFailure):
    pass


class ProviderContextOverflow(ProviderFailure):
    pass


class ProviderOutputLimit(ProviderFailure):
    pass


class ProviderRequestRejected(ProviderFailure):
    pass


class InvalidToolCall(AssistantError):
    pass


class ParallelToolCallsRejected(InvalidToolCall):
    pass


class ToolAuthorizationDenied(AssistantError):
    pass


class ToolExecutionFailed(AssistantError):
    pass


class ResearchUnavailable(ToolExecutionFailed):
    pass


class AuditPersistenceFailed(AssistantError):
    pass


class SessionNotFound(AssistantError):
    pass


class SessionExpired(AssistantError):
    pass


class SessionOwnershipError(AssistantError):
    pass
