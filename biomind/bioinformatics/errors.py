"""Shared errors separating external API failures from bad user input."""


class ExternalServiceError(RuntimeError):
    """Base error for failures talking to external bioinformatics services."""

    def __init__(
        self,
        service_name: str,
        message: str,
        *,
        retryable: bool = True,
        status_code: int | None = None,
    ) -> None:
        super().__init__(f"[{service_name}] {message}")
        self.service_name = service_name
        self.retryable = retryable
        self.status_code = status_code


class ExternalServiceTimeoutError(ExternalServiceError):
    """Raised when an external service takes too long to answer."""

    def __init__(self, service_name: str, message: str = "Request timed out.") -> None:
        super().__init__(service_name, message, retryable=True)
