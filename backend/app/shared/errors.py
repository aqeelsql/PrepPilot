class AppError(Exception):
    """Base for domain errors that should surface as {"success": False, "message": ...}."""

    status_code = 500

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code


class BadRequestError(AppError):
    status_code = 400


class UnauthorizedError(AppError):
    status_code = 401


class ForbiddenError(AppError):
    status_code = 403


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409


class UnprocessableEntityError(AppError):
    status_code = 422


class ServiceUnavailableError(AppError):
    status_code = 503


class SpeechServiceError(RuntimeError):
    """Raised by question_gen (TTS) and voice (STT) when Deepgram is unavailable/misconfigured."""
