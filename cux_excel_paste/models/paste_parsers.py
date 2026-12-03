"""Locale-tolerant parsing of spreadsheet cell texts.

These helpers are pure functions (no ORM access) so that the detection and
conversion rules can be unit tested on their own. They never raise on
unexpected input except ``ValueError`` from the ``parse_*`` functions, which
callers turn into a cell warning.
"""
import datetime
import re
import unicodedata

from .paste_hanzi import to_simplified

EMPTY_MARKERS = {"", "-", "--", "/", "n/a", "na", "null", "none", "无", "無", "なし", "-/-"}

TRUE_WORDS = {"1", "true", "yes", "y", "t", "x", "on", "√", "✓", "✔", "是", "对", "有"}
FALSE_WORDS = {"0", "false", "no", "n", "f", "off", "×", "✗", "否", "无", "没有"}

# compared once folded (see fold()): "合計", "總計", "Grand Total", "Gesamt"
TOTAL_WORDS = (
    "合计", "总计", "小计", "共计", "累计", "total", "subtotal", "sub total", "sum", "grand total",
    "gesamt", "summe", "totaal", "totale", "tổng", "รวม", "합계", "총계",
)

_CURRENCY_RE = re.compile(r"[¥￥$€£₩₹฿]|\b(?:rmb|cny|usd|eur|hkd|twd|jpy)\b|元", re.IGNORECASE)
_NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?", re.IGNORECASE)
_THOUSANDS_COMMA_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_THOUSANDS_DOT_RE = re.compile(r"^[+-]?\d{1,3}(?:\.\d{3})+(?:,\d+)?")
_CJK_DATE_RE = re.compile(r"(\d{2,4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?")
_TIME_RE = re.compile(
    r"^(?P<date>.+?)[\sT]+(?P<time>\d{1,2}:\d{2}(?::\d{2})?)\s*(?P<ampm>am|pm)?$",
    re.IGNORECASE,
)
# WPS keeps a picture placed in a cell as a formula: =DISPIMG("ID_3922FF...",1)
_PICTURE_RE = re.compile(r'^=?\s*(?:_xlfn\.)?DISPIMG\(\s*"([^"]+)"', re.IGNORECASE)
_HEADER_PUNCT_RE = re.compile(r"[\s_\-:：*#.。,，()（）\[\]【】{}/\\|'\"`“”‘’]+")

DATE_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d",
    "%d/%m/%Y", "%m/%d/%Y", "%d.%m.%Y", "%d-%m-%Y",
    "%d/%m/%y", "%m/%d/%y", "%y-%m-%d", "%y/%m/%d",
    "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%b %d %Y", "%b %d, %Y",
    "%d %B %Y", "%B %d %Y", "%B %d, %Y",
)
TIME_FORMATS = ("%H:%M:%S", "%H:%M", "%I:%M:%S %p", "%I:%M %p")

# Excel stores dates as a number of days since 1899-12-30; a pasted cell that
# kept that raw serial is only accepted in this range (years ~1954 to ~2119).
EXCEL_EPOCH = datetime.date(1899, 12, 30)
EXCEL_SERIAL_RANGE = (20000, 80000)


def nfkc(text):
    """Normalize full-width characters (１２３, ＡＢＣ, ，) to their ASCII form."""
    return unicodedata.normalize("NFKC", str(text or ""))


def squash(text):
    """Collapse white space, keeping the characters as typed."""
    return re.sub(r"\s+", " ", str(text or "")).strip()


def clean(text):
    """Collapse white space and normalize full-width characters (for comparisons)."""
    return squash(nfkc(text))


def is_empty(text):
    return clean(text).lower() in EMPTY_MARKERS


def strip_accents(text):
    """Latin letters without their accents ("Quantité" is "Quantite"); the
    other scripts are kept as they are (a Japanese dakuten is no accent)."""
    if text.isascii():
        return text
    out = []
    for char in text:
        if "\u00c0" <= char <= "\u024f" or "\u1e00" <= char <= "\u1eff":
            out.append("".join(c for c in unicodedata.normalize("NFKD", char)
                               if not unicodedata.combining(c)))
        else:
            out.append(char)
    return "".join(out)


def fold(text):
    """A text in a form that does not depend on how it was written: full-width
    characters, Traditional Chinese and Japanese kanji, accents and case."""
    return to_simplified(strip_accents(clean(text))).lower()


def norm_header(text):
    """Key used to compare a header cell with field labels and synonyms:
    "單價（元）", "単価", "Unit-Price" and "unit price" compare as "单价元",
    "单价", "unitprice"."""
    return _HEADER_PUNCT_RE.sub("", fold(text))


def norm_alias(text):
    """Key used to remember what a pasted text refers to."""
    return fold(text)


# compared with folded texts: "Tổng" is folded to "tong"
_TOTAL_FOLDED = tuple(dict.fromkeys(fold(word) for word in TOTAL_WORDS))
# "合计金额", "合计数量", "合计数": what a total is of
_TOTAL_OF = ("金额", "数量", "数", "额", "价")


def picture_id(text):
    """Identifier of the picture a cell holds, for a picture placed in a cell.

    Only the identifier is copied with the cell: the picture itself stays in
    the spreadsheet file.
    """
    match = _PICTURE_RE.match(clean(text))
    return match.group(1) if match else None


def looks_like_total(text):
    """"合计", "合计：", "合计金额", "Total:", "Sum 2024" — not "Summer hat",
    "TotalEnergies 5W30" or the accounts "累计折旧", "累计摊销": the word must
    end there, or be followed by what a total is of (金额, 数量)."""
    value = fold(text)
    for word in _TOTAL_FOLDED:
        if value == word:
            return True
        if not value.startswith(word):
            continue
        rest = value[len(word):]
        following = rest[0]
        if word.isascii():
            if not (following.isascii() and following.isalpha()):
                return True
        elif not following.isalpha() or rest.startswith(_TOTAL_OF):
            return True
    return False


# "1.5万", "2亿元" (元 is dropped as a currency), "3千", "3k": not 1.5, 2 or 3
_MULTIPLIER_PREFIXES = (("百万", 1e6), ("万", 1e4), ("萬", 1e4), ("亿", 1e8), ("億", 1e8))
# alone only: "3千克" is 3 kilograms
_MULTIPLIER_WORDS = {"千": 1e3, "k": 1e3}


def _multiplier(rest):
    if rest.lower() in _MULTIPLIER_WORDS:
        return _MULTIPLIER_WORDS[rest.lower()]
    for prefix, factor in _MULTIPLIER_PREFIXES:
        if rest.startswith(prefix):
            return factor
    return 1


def parse_number(text, decimal_point=".", thousands_sep=","):
    """Return ``(value, is_percent, trailing_text)`` for a numeric cell.

    Accepts currency symbols, thousands separators of both conventions,
    accounting negatives ``(1,234.50)``, percentages and a trailing unit such
    as ``10 pcs`` or ``10个``. Raises ``ValueError`` otherwise.
    """
    s = clean(text)
    if not s:
        raise ValueError("empty")
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    s = _CURRENCY_RE.sub("", s).replace(" ", "").replace(" ", "")
    is_percent = s.endswith("%")
    if is_percent:
        s = s[:-1]
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        # "1,234" is a thousands separator, except where the comma is the
        # decimal point of the user's language ("1,5" / "1,234" = 1.234)
        if s.count(",") > 1 or (decimal_point != "," and _THOUSANDS_COMMA_RE.match(s)):
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
    elif decimal_point == "," and thousands_sep == "." and _THOUSANDS_DOT_RE.match(s):
        s = s.replace(".", "")
    s = s.replace("'", "")
    match = _NUMBER_RE.match(s)
    if not match:
        raise ValueError("not a number")
    rest = s[match.end():].strip()
    if re.search(r"\d", rest):
        raise ValueError("not a number")
    value = float(match.group(0))
    factor = _multiplier(rest)
    if factor != 1:
        value = round(value * factor, 6)
    if negative:
        value = -value
    return value, is_percent, rest


def parse_bool(text):
    value = clean(text).lower()
    if value in TRUE_WORDS:
        return True
    if value in FALSE_WORDS:
        return False
    raise ValueError("not a boolean")


def _strip_cjk_date(text):
    return _CJK_DATE_RE.sub(lambda m: f"{m.group(1)}-{m.group(2)}-{m.group(3)}", text)


def parse_date(text, lang_format=None):
    s = _strip_cjk_date(clean(text))
    if re.fullmatch(r"\d{5}(?:\.\d+)?", s):
        serial = float(s)
        if EXCEL_SERIAL_RANGE[0] < serial < EXCEL_SERIAL_RANGE[1]:
            return EXCEL_EPOCH + datetime.timedelta(days=int(serial))
    formats = ([lang_format] if lang_format else []) + list(DATE_FORMATS)
    for fmt in formats:
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError("not a date")


def parse_datetime(text, lang_date_format=None, lang_time_format=None):
    """Return a naive datetime in the user's local time."""
    s = _strip_cjk_date(clean(text))
    if re.fullmatch(r"\d{5}(?:\.\d+)?", s):
        serial = float(s)
        if EXCEL_SERIAL_RANGE[0] < serial < EXCEL_SERIAL_RANGE[1]:
            base = datetime.datetime.combine(EXCEL_EPOCH, datetime.time())
            return base + datetime.timedelta(days=serial)
    match = _TIME_RE.match(s)
    if not match:
        return datetime.datetime.combine(parse_date(s, lang_date_format), datetime.time())
    day = parse_date(match.group("date"), lang_date_format)
    time_text = match.group("time") + (f" {match.group('ampm').upper()}" if match.group("ampm") else "")
    formats = ([lang_time_format] if lang_time_format else []) + list(TIME_FORMATS)
    for fmt in formats:
        try:
            moment = datetime.datetime.strptime(time_text, fmt).time()
        except ValueError:
            continue
        return datetime.datetime.combine(day, moment)
    raise ValueError("not a datetime")


def split_many(text):
    """Split a cell listing several records (taxes, tags)."""
    parts = re.split(r"[,，;；、|\n]+", nfkc(text))
    return [part.strip() for part in parts if part.strip()]


def profile_column(values, decimal_point=".", thousands_sep=","):
    """Summarize the content of a column for the layout detection."""
    texts = [clean(v) for v in values]
    filled = [v for v in texts if v and not is_empty(v)]
    stats = {
        "count": len(filled),
        "numeric": 0,
        "integer": 0,
        "percent": 0,
        "date": 0,
        "picture": sum(1 for v in filled if picture_id(v)),
        "avg_len": (sum(len(v) for v in filled) / len(filled)) if filled else 0,
        "numbers": [],
    }
    decimals = re.compile(re.escape(decimal_point) + r"\d")
    for value in texts:
        if not value or is_empty(value):
            # one number per row, so that the columns compare row by row
            stats["numbers"].append(None)
            continue
        try:
            number, is_percent, _rest = parse_number(value, decimal_point, thousands_sep)
        except ValueError:
            number = None
        if number is not None:
            stats["numeric"] += 1
            stats["numbers"].append(number)
            if is_percent:
                stats["percent"] += 1
            # "1,000" is a whole number, "12.50" is not
            if float(number).is_integer() and not decimals.search(value):
                stats["integer"] += 1
            continue
        stats["numbers"].append(None)
        try:
            parse_date(value)
            stats["date"] += 1
        except ValueError:
            pass
    count = stats["count"] or 1
    stats["numeric_ratio"] = stats["numeric"] / count
    stats["integer_ratio"] = stats["integer"] / count
    stats["percent_ratio"] = stats["percent"] / count
    stats["date_ratio"] = stats["date"] / count
    if not stats["count"]:
        stats["kind"] = "e"
    elif stats["picture"] * 2 >= stats["count"]:
        stats["kind"] = "p"
    elif stats["numeric_ratio"] >= 0.8:
        stats["kind"] = "n"
    elif stats["date_ratio"] >= 0.8:
        stats["kind"] = "d"
    else:
        stats["kind"] = "t"
    return stats
