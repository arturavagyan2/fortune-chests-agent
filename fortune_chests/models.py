from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
import re


class DataError(ValueError):
    pass


class IncompleteDataError(DataError):
    pass


def integer(value, name, minimum=0):
    if type(value) is not int or value < minimum or value > 2**63 - 1:
        raise DataError(f"{name} must be an integer in [{minimum}, 2**63-1]")
    return value


def nonempty(value, name):
    if not isinstance(value, str) or not value.strip():
        raise DataError(f"{name} must be nonempty text")
    return value.strip()


def validate_session_map(value):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise DataError("session_map must be an object mapping display strings to full IDs or aliases")
    for key, target in value.items():
        nonempty(key, "session_map key")
        nonempty(target, "session_map value")
    return value


def benchmark(value):
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise DataError("invalid RTP benchmark") from exc
    if not result.is_finite() or not 0 <= result <= 100:
        raise DataError("RTP benchmark must be between 0 and 100 percent")
    return str(result)


def money_minor(text, currency="EUR", decimal_separator=","):
    """Strict locale-aware parsing. No float intermediates or rounding.

    EUR is the only verified currency. Choose '.' explicitly for dot-decimal
    input; grouping uses the other separator or spaces, in groups of three.
    """
    if currency != "EUR" or decimal_separator not in (",", "."):
        raise DataError("only EUR and explicit comma/dot decimal locales are supported")
    value = nonempty(text, "money").replace("\u200e", "").replace("\u200f", "")
    value = value.replace("\xa0", " ").replace("\u202f", " ").strip()
    if "€" in value and "EUR" in value:
        raise DataError("multiple currency markers")
    if value.startswith("€"):
        value = value[1:].strip()
    elif value.endswith("€"):
        value = value[:-1].strip()
    elif value.endswith("EUR"):
        value = value[:-3].strip()
    group = "." if decimal_separator == "," else ","
    parts = value.split(decimal_separator)
    if len(parts) > 2 or (len(parts) == 2 and not re.fullmatch(r"\d{1,2}", parts[1])):
        raise DataError(f"invalid decimal amount: {text!r}")
    whole = parts[0]
    separators = [s for s in (group, " ") if s in whole]
    if len(separators) > 1:
        raise DataError("mixed thousands separators")
    if separators:
        sep = re.escape(separators[0])
        if not re.fullmatch(rf"\d{{1,3}}(?:{sep}\d{{3}})+", whole):
            raise DataError("invalid thousands grouping")
        whole = whole.replace(separators[0], "")
    if not re.fullmatch(r"[0-9]+", whole):
        raise DataError(f"invalid nonnegative money: {text!r}")
    cents = parts[1].ljust(2, "0") if len(parts) == 2 else "00"
    return int(whole) * 100 + int(cents)


@dataclass(frozen=True)
class Spin:
    game: str
    session_id: str
    round_number: int
    currency: str
    wager_minor: int
    payout_minor: int
    time_display_raw: str

    def __post_init__(self):
        for name in ("game", "session_id", "currency", "time_display_raw"):
            nonempty(getattr(self, name), name)
        if "…" in self.session_id or "..." in self.session_id:
            raise DataError("abbreviated session requires an explicit session map")
        if self.currency != "EUR":
            raise DataError("unsupported currency; only EUR is verified")
        integer(self.round_number, "round_number", 1)
        integer(self.wager_minor, "wager_minor", 1)
        integer(self.payout_minor, "payout_minor")

    def to_dict(self):
        return asdict(self)


@dataclass
class ParseResult:
    records: list = field(default_factory=list)  # (Spin, logical row index)
    issues: list = field(default_factory=list)   # {row, message}
    skipped_rows: int = 0
