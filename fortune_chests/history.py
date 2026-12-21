"""Read captured HTML and sanitized observations; never infer absent rounds."""
from html.parser import HTMLParser
import json

from .models import DataError, ParseResult, Spin, money_minor, validate_session_map


class Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.table = None
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            if self.table is not None:
                raise DataError("nested tables are not supported")
            self.table = []
        elif self.table is not None:
            if tag == "tr":
                if self.row is not None:
                    raise DataError("unclosed table row")
                self.row = []
            elif tag in ("td", "th") and self.row is not None:
                if self.cell is not None:
                    raise DataError("unclosed table cell")
                try:
                    span = int(attrs.get("rowspan", "1"))
                    colspan = int(attrs.get("colspan", "1"))
                except ValueError as exc:
                    raise DataError("invalid cell span") from exc
                if not 1 <= span <= 100000 or colspan != 1:
                    raise DataError("invalid rowspan or unsupported colspan")
                self.cell = {"text": [], "span": span, "header": tag == "th"}

    def handle_data(self, text):
        if self.cell is not None:
            self.cell["text"].append(text)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.cell["text"] = " ".join("".join(self.cell["text"]).split())
            self.row.append(self.cell)
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.cell is not None:
                raise DataError("unclosed table cell")
            self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            if self.row is not None:
                raise DataError("unclosed table row")
            self.tables.append(self.table)
            self.table = None


def expanded_rows(rows):
    """Place real cells around carried rowspan cells, decrementing each row."""
    carry = {}
    for row in rows:
        current = {col: text for col, (text, _) in carry.items()}
        following = {col: (text, remaining - 1) for col, (text, remaining) in carry.items()
                     if remaining > 1}
        col = 0
        for cell in row:
            while col in current:
                col += 1
            current[col] = cell["text"]
            if cell["span"] > 1:
                following[col] = (cell["text"], cell["span"] - 1)
            col += 1
        yield [current[i] for i in range(max(current, default=-1) + 1)]
        carry = following
    if carry:
        raise DataError("rowspan extends beyond captured table; capture is incomplete")


REQUIRED = {"GAME", "CURRENCY", "SESSION", "TIME", "ROUNDS", "BET", "WIN"}


def parse_html(text, *, game="Fortune Chests", session_map=None, decimal_separator=","):
    session_map = validate_session_map(session_map)
    result = ParseResult()
    parser = Tables()
    parser.feed(text)
    parser.close()
    if parser.table is not None:
        raise DataError("unclosed table; truncated capture")
    matched = 0
    for table in parser.tables:
        if not table:
            continue
        header = [c["text"].upper() for c in table[0]]
        if not REQUIRED.issubset(header):
            continue
        matched += 1
        if len(set(header)) != len(header):
            raise DataError("duplicate History column")
        rows = list(expanded_rows(table))
        for index, row in enumerate(rows[1:], 1):
            try:
                if len(row) != len(header):
                    raise DataError("History row width differs from header")
                values = dict(zip(header, row))
                if values["GAME"] != game:
                    result.skipped_rows += 1
                    continue
                display = values["SESSION"]
                session = (session_map or {}).get(display, display)
                number = values["ROUNDS"]
                if not number.isascii() or not number.isdigit():
                    raise DataError("invalid round number")
                spin = Spin(game, session, int(number), values["CURRENCY"],
                            money_minor(values["BET"], values["CURRENCY"], decimal_separator),
                            money_minor(values["WIN"], values["CURRENCY"], decimal_separator),
                            values["TIME"])
                result.records.append((spin, index))
            except (DataError, KeyError) as exc:
                result.issues.append({"row": index, "message": str(exc)})
    if matched != 1:
        raise DataError(f"expected one verified History table; found {matched}")
    return result


def parse_json(text, *, configuration_id, game="Fortune Chests", session_map=None):
    session_map = validate_session_map(session_map)
    try:
        rows = json.loads(text)
    except json.JSONDecodeError as exc:
        raise DataError(f"invalid observation JSON: {exc.msg}") from exc
    if not isinstance(rows, list):
        raise DataError("observation JSON must be a list")
    result = ParseResult()
    for index, item in enumerate(rows, 1):
        try:
            if not isinstance(item, dict):
                raise DataError("observation must be an object")
            if item["configuration_id"] != configuration_id:
                raise DataError("configuration mismatch")
            if item["game"] != game:
                result.skipped_rows += 1
                continue
            display = item.get("session_id", item.get("session_alias"))
            session = (session_map or {}).get(display, display)
            result.records.append((Spin(game, session, item["round_number"], item["currency"],
                                        item["wager_minor"], item["payout_minor"],
                                        item["time_display_raw"]), index))
        except (DataError, KeyError, TypeError) as exc:
            result.issues.append({"row": index, "message": str(exc)})
    return result
