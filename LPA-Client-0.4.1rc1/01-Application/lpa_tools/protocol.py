"""Transport-neutral contracts. No network implementation is shipped here."""
from dataclasses import dataclass, field
from typing import Protocol

# Relative resource paths defined in technical guide IV.C.1 and IV.C.4.
ASSESSMENTS = '/single-family/loan-advisor-suite/loan-product-advisor/v1/underwriting-assessment/requests'
RESULTS = '/single-family/loan-advisor-suite/loan-product-advisor/v1/underwriting-assessment/responses/'

@dataclass(frozen=True)
class Request:
    method: str
    path: str
    headers: dict[str, str] = field(default_factory=dict, repr=False)
    body: bytes = field(default=b'', repr=False)

@dataclass(frozen=True)
class Response:
    status: int
    body: bytes = field(repr=False)

class TransportFailure(Exception):
    """Delivery/outcome is uncertain. Never automatically repeat a POST."""

class Transport(Protocol):
    def exchange(self, request: Request) -> Response: ...

class HeaderProvider(Protocol):
    def headers(self, now: float) -> dict[str, str]: ...

class Clock(Protocol):
    def now(self) -> float: ...
