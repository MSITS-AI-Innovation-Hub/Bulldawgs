"""Error type for the runbook service."""


class RunbookError(Exception):
    """A request the service refuses, with the HTTP status and a code the client can act on."""

    def __init__(self, status, code, message, field=None):
        super().__init__(message)
        self.status, self.code, self.message, self.field = status, code, message, field
