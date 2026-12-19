"""Inclusive business dates. Relative dates refer to the published demo clock, not wall time."""

import re
from dataclasses import dataclass
from datetime import date, timedelta

DAY = timedelta(days=1)
MONTHS = (
    "январь января январе январем january jan",
    "февраль февраля феврале февралем february feb",
    "март марта марте мартом march mar",
    "апрель апреля апреле апрелем april apr",
    "май мая мае маем may",
    "июнь июня июне июнем june jun",
    "июль июля июле июлем july jul",
    "август августа августе августом august aug",
    "сентябрь сентября сентябре сентябрем september sep",
    "октябрь октября октябре октябрем october oct",
    "ноябрь ноября ноябре ноябрем november nov",
    "декабрь декабря декабре декабрем december dec",
)
_MONTH = {variant: idx for idx, names in enumerate(MONTHS, 1) for variant in names.split()}
_MONTH_PATTERN = "|".join(_MONTH)
_QUARTER = {
    v: i
    for i, words in enumerate(
        (
            "первый первом первого i first 1",
            "второй втором второго ii second 2",
            "третий третьем третьего iii third 3",
            "четвертый четвертом четвертого iv fourth 4",
        ),
        1,
    )
    for v in words.split()
}
_QUARTER_PATTERN = "|".join(_QUARTER)
_YEAR = r"(?:19|20|21)\d{2}"
_YEAR_SUFFIX = re.compile(rf"\b(?P<year>{_YEAR})(?P<suffix> *(?:г(?:од(?:а|у|ом)?)?\.?|year))(?!\w)")
_YEAR_PREFIX = re.compile(r"\b(?:за|в|с|от|до|по|in|during|for|from|through|to) *$")
_YEAR_PAIR = re.compile(r"\s*(?:и|and|по|до|through|to|[-–—]|vs|versus)\s*")
_DURATION = {
    "один": 1,
    "одну": 1,
    "one": 1,
    "два": 2,
    "две": 2,
    "двух": 2,
    "two": 2,
    "три": 3,
    "трех": 3,
    "three": 3,
    "четыре": 4,
    "четырех": 4,
    "four": 4,
}
_DURATION_PATTERN = "|".join(_DURATION)
_THIS_YEAR = r"(?:этого|текущего) года|(?:of )?(?:this|the current) year"
_TOKEN = re.compile(
    rf"\b(?:"
    rf"(?P<iso>{_YEAR}-\d{{2}}-\d{{2}})|(?P<ru>\d{{1,2}}\.\d{{1,2}}\.{_YEAR})"
    rf"|(?P<ym>{_YEAR}-\d{{2}})|(?P<yq>{_YEAR}-?q[1-4])"
    rf"|(?:(?P<day>\d{{1,2}}) +)?(?P<month>{_MONTH_PATTERN})(?: +(?:(?P<my>{_YEAR})|(?P<my_rel>{_THIS_YEAR})))?"
    rf"|(?:q(?P<q>[1-4])|(?P<quarter>{_QUARTER_PATTERN})(?:-й)? +(?:квартал[аые]?|quarters?))"
    rf"(?: +(?:(?P<qy>{_YEAR})|(?P<qy_rel>{_THIS_YEAR})))?"
    rf"|(?P<year>{_YEAR})|(?P<dayword>вчера|сегодня|today|yesterday)"
    rf"|(?P<relative>последн(?:ий|юю|ие|их|ем|ей)|прошл(?:ый|ую|ом|ой)|предыдущ(?:ий|ую|ем|ей)|"
    rf"текущ(?:ий|ую|ем)|этот|эту|этом|last|previous|current|this|past)"
    rf"(?: +(?P<n>\d{{1,3}}|{_DURATION_PATTERN}))? +(?P<scale>квартал[ае]?|кварталов|месяц[ае]?|месяцев|"
    rf"год[ау]?|лет|недел[юеиь]|дней|дня|день|quarters?|months?|years?|weeks?|days?)"
    rf")\b"
)
_LINK = re.compile(r"\s*(?:по|до|through|to|[-–—])\s*")
_INCLUSIVE = re.compile(r"\s*,?\s*(?:включительно|inclusive|including both dates)\b")


def _add_months(day: date, months: int) -> date:
    year, m = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, m + 1, 1)


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    def __post_init__(self):
        if self.end < self.start:
            raise ValueError

    @property
    def label(self):
        return f"{self.start:%d.%m.%Y} – {self.end:%d.%m.%Y}"

    def contains(self, value: str):
        return self.start.isoformat() <= value <= self.end.isoformat()

    def previous(self):
        if self.start.day == 1 and (self.end + DAY).day == 1:
            span = (self.end.year - self.start.year) * 12 + self.end.month - self.start.month + 1
            return Period(_add_months(self.start, -span), self.start - DAY)
        return Period(self.start - (self.end - self.start) - DAY, self.start - DAY)

    def state(self):
        return [self.start.isoformat(), self.end.isoformat()]

    @classmethod
    def calendar(cls, year, month, size):
        first = date(year, month, 1)
        return cls(first, _add_months(first, size) - DAY)


def _relative(m, anchor):
    count = m["n"] or "1"
    n = int(count) if count.isdecimal() else _DURATION[count]
    if n < 1 or n > 120:
        raise ValueError
    current = m["relative"].startswith(("эт", "текущ", "this", "current"))
    if current and n != 1:
        raise ValueError
    scale = m["scale"]
    if scale.startswith(("д", "day")):
        end = anchor if current else anchor - DAY
        return Period(end - (n - 1) * DAY, end)
    if scale.startswith(("нед", "week")):
        first = anchor - anchor.weekday() * DAY
        if current:
            return Period(first, first + 6 * DAY)
        return Period(first - 7 * n * DAY, first - DAY)
    size = 3 if scale.startswith(("кв", "qua")) else 12 if scale.startswith(("год", "лет", "y")) else 1
    first = date(anchor.year, 1 + (anchor.month - 1) // size * size, 1)
    if current:
        return Period.calendar(first.year, first.month, size)
    return Period(_add_months(first, -size * n), first - DAY)


def _parse(m, anchor, default_year):
    month_year = anchor.year if m["my_rel"] else int(m["my"] or default_year)
    if m["iso"] or m["ru"] or m["day"] or m["dayword"]:
        if m["iso"]:
            day = date.fromisoformat(m["iso"])
        elif m["ru"]:
            dd, mm, yyyy = map(int, m["ru"].split("."))
            day = date(yyyy, mm, dd)
        elif m["day"]:
            day = date(month_year, _MONTH[m["month"]], int(m["day"]))
        else:
            day = anchor - DAY if m["dayword"] in {"вчера", "yesterday"} else anchor
        return Period(day, day)
    if m["relative"]:
        return _relative(m, anchor)
    if m["year"]:
        return Period.calendar(int(m["year"]), 1, 12)
    if m["ym"]:
        return Period.calendar(int(m["ym"][:4]), int(m["ym"][5:]), 1)
    if m["month"]:
        return Period.calendar(month_year, _MONTH[m["month"]], 1)
    if m["yq"]:
        year, quarter = int(m["yq"][:4]), int(m["yq"][-1])
    else:
        year = anchor.year if m["qy_rel"] else int(m["qy"] or default_year)
        quarter = int(m["q"]) if m["q"] else _QUARTER[m["quarter"]]
    return Period.calendar(year, 1 + 3 * (quarter - 1), 3)


def extract(
    text: str, anchor: date, context_years: set[int] | None = None
) -> tuple[str, list[Period], bool]:
    """Normalize paired quarters/dates, retain unmatched tokens for strict validation."""
    text = re.sub(
        rf"\b({_QUARTER_PATTERN}) (и|and|vs) ({_QUARTER_PATTERN}) (кварталы?|кварталов|quarters?)\b",
        r"\1 квартал \2 \3 квартал",
        text,
    )
    text = re.sub(
        rf"\b(\d{{1,2}})\s*(по|[-–—])\s*(\d{{1,2}}) +({_MONTH_PATTERN})\b", r"\1 \4 \2 \3 \4", text
    )
    marked_years = set()

    def mark_year(m):
        marked_years.add(m.start("year"))
        return m["year"] + " " * len(m["suffix"])

    text = _YEAR_SUFFIX.sub(mark_year, text)
    matches = []
    for token in _TOKEN.finditer(text):
        # A bare number is not necessarily a calendar year: "заказ 2026" and
        # "заказы на 2100" are ambiguous outside a recognized temporal span.
        if token["year"] and token.start() not in marked_years:
            paired = matches and (matches[-1]["year"] or matches[-1]["ym"] or matches[-1]["iso"])
            linked = paired and _YEAR_PAIR.fullmatch(text[matches[-1].end() : token.start()])
            if not linked and not _YEAR_PREFIX.search(text[: token.start()].rstrip()):
                continue
        matches.append(token)
    if not matches:
        return text, [], False
    if len(matches) > 4:
        raise ValueError
    # Resolve omitted years only from date tokens, never from numeric qualifiers.
    years = set()
    for token in matches:
        year = token["year"] or token["my"] or token["qy"]
        if not year and (token["iso"] or token["ym"] or token["yq"]):
            year = token[0][:4]
        if token["ru"]:
            year = token["ru"].rsplit(".", 1)[-1]
        if year:
            years.add(int(year))
        elif token["my_rel"] or token["qy_rel"]:
            years.add(anchor.year)
    implied = years or context_years or set()
    default_year = next(iter(implied)) if len(implied) == 1 else anchor.year
    periods, chunks = [], []
    end = 0
    relative = False
    for m in matches:
        missing_year = (m["month"] and not (m["my"] or m["my_rel"])) or (
            (m["q"] or m["quarter"]) and not (m["qy"] or m["qy_rel"])
        )
        if missing_year and len(implied) > 1:
            raise ValueError
        current = _parse(m, anchor, default_year)
        relative |= bool(
            m["relative"] or m["dayword"] or m["my_rel"] or m["qy_rel"] or (missing_year and not implied)
        )
        gap = text[end : m.start()]
        if periods and gap.strip() in {"с", "со"}:
            gap = " и "
        ranged = bool(periods and _LINK.fullmatch(gap))
        if ranged:
            if not chunks or not chunks[-1].endswith(" ~ "):
                raise ValueError
            current = Period(periods.pop().start, current.end)
            chunks[-1] = re.sub(r"\b(?:с|от|from)\s* ~ $", " ~ ", chunks[-1]).replace(" ~ ", " ")
        else:
            chunks.append(gap + " ~ ")
        periods.append(current)
        end = m.end()
        if ranged and (extra := _INCLUSIVE.match(text, end)):
            end = extra.end()
    chunks.append(text[end:])
    if len(periods) > 2:
        raise ValueError
    # Bare 'from' or 'until' cannot be interpreted as a single date.
    text = "".join(chunks)
    if re.search(r"\b(?:с|от|до|по|from|until|before|after)\s*~", text):
        raise ValueError
    return text.replace("~", " "), periods, relative
