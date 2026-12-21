"""Future integration boundary only. No network/browser implementation."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class Authorization:
    environment: str
    approval_reference: str
    valid_until: datetime
    virtual_money_only: bool = True

    def require(self):
        if (not self.environment.strip() or not self.approval_reference.strip() or
            not self.virtual_money_only or self.valid_until.tzinfo is None or
            self.valid_until <= datetime.now(timezone.utc)):
            raise PermissionError("current, scoped authorization for a virtual-money environment is required")


@dataclass(frozen=True)
class Capture:
    html: str
    captured_at_utc: str
    session_id: str
    configuration_id: str
    evidence_reference: str
    settlement_evidence: str


class AuthorizedLiveSource(ABC):
    """Subclass only in a separately authorized integration.

    capture() deliberately does not start a spin. Implementations must verify
    loaded configuration, final bonus settlement and complete capture scope.
    """
    def __init__(self, authorization: Authorization):
        self.authorization = authorization
        self.authorization.require()

    def capture(self) -> Capture:
        self.authorization.require()
        return self._capture_settled_history()

    @abstractmethod
    def _capture_settled_history(self) -> Capture:
        raise NotImplementedError
