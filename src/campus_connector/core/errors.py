"""Domain exception hierarchy shared by MCP tools and FastAPI endpoints."""


class CampusError(Exception):
    """Base application error with a stable machine-readable code."""

    code: str = "CAMPUS_ERROR"
    http_status: int = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(CampusError):
    code = "NOT_FOUND"
    http_status = 404


class ValidationError(CampusError):
    code = "VALIDATION_ERROR"
    http_status = 422


class AuthenticationError(CampusError):
    code = "UNAUTHENTICATED"
    http_status = 401


class AuthorizationError(CampusError):
    code = "FORBIDDEN"
    http_status = 403


class ExternalServiceError(CampusError):
    code = "EXTERNAL_SERVICE_ERROR"
    http_status = 502
