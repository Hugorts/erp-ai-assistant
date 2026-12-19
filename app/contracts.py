"""v3: typed public responses; numeric data is independent from display strings."""

from typing import Annotated, Literal

from pydantic import UUID4, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.routes.chat import SessionID

SourceId = Literal["postgres", "odoo"]
Profile = Literal["auto", "light", "manual", "off"]
Amount = int | float
Route = Literal[
    "customers",
    "orders",
    "sales",
    "stock",
    "moves",
    "compare",
    "combined",
    "docs",
    "clarify",
    "unsupported",
]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Turn(Schema):
    message: str = Field(min_length=1, max_length=1000, examples=["Продажи Авроры за последний квартал"])
    session_id: SessionID | None = None
    request_id: UUID4 | None = None

    @field_validator("message")
    @classmethod
    def printable(cls, value):
        value = value.strip()
        if not value or not value.replace("\n", " ").replace("\t", " ").replace("\r", " ").isprintable():
            raise ValueError("Invalid input")
        return value


class Cancel(Schema):
    request_id: UUID4


class LocalModel(Schema):
    state: Literal["off", "offline", "loading", "ready", "busy"]
    profile: Profile
    reason: Literal["memory", "idle", "startup", "health", "config", "stopped"] | None = None
    active: str | None
    models: list[str]
    latency_ms: Amount | None


class ModelChoice(Schema):
    profile: Profile
    model: Annotated[str, Field(min_length=1, max_length=92, pattern=r"^[A-Za-z0-9._-]+$")] | None = None

    @model_validator(mode="after")
    def consistent(self):
        if (self.profile == "manual") != (self.model is not None):
            raise ValueError("Expected a registered model in manual mode only")
        return self


class State(Schema):
    profile: Literal["quick", "full", "portable"]
    source: SourceId
    database: bool
    knowledge: bool
    ai: LocalModel
    examples: list[str]
    manage_knowledge: bool


class Point(Schema):
    label: str
    value: Amount
    unit: str


class Chart(Schema):
    kind: Literal["bar", "line"]
    points: list[Point]


class Record(Schema):
    model: Literal["res.partner", "sale.order", "stock.quant", "stock.picking"]
    id: Annotated[int, Field(strict=True, gt=0)]
    name: str
    url: str

    @model_validator(mode="after")
    def target(self):
        section = {
            "res.partner": "customers",
            "sale.order": "orders",
            "stock.quant": "stock",
            "stock.picking": "moves",
        }[self.model]
        if self.url != f"http://127.0.0.1:18069/odoo/erp-demo-{section}/{self.id}":
            raise ValueError("An ERP reference must be the configured form for its id")
        return self


class Refinement(Schema):
    label: Literal["Период", "Группировка", "Клиент"]
    options: list[tuple[str, str]]


class Analysis(Schema):
    refinements: list[Refinement] = Field(default_factory=list)
    title: str
    definition: str
    period: str
    filters: list[str]
    currency: Literal["RUB"] | None
    unit: str | None
    truncated: bool
    retrieved_at: str
    kpis: list[Point]
    chart: Chart | None
    records: list[Record]
    values: list[list[str | int | float | None]]
    row_sources: list[list[int]]


class Citation(Schema):
    id: str
    title: str
    section: str
    heading: str
    quote: str
    version: str


class CatalogItem(Schema):
    id: str
    title: str
    category: str
    version: str
    date: str
    indexed: bool
    editable: bool


class Section(Schema):
    id: str
    title: str
    text: str


class Article(CatalogItem):
    sections: list[Section]
    text: str | None = None


class Draft(Schema):
    title: Annotated[str, Field(min_length=1, max_length=100)]
    category: Annotated[str, Field(min_length=1, max_length=48)]
    text: Annotated[str, Field(min_length=1, max_length=5000)]


class Result(Schema):
    status: Literal["ok", "empty", "clarify", "unsupported"]
    source: SourceId
    route: Route
    response: str
    suggestions: list[str]
    columns: list[str]
    rows: list[list[str]]
    analysis: Analysis | None
    citations: list[Citation]
    generated: bool = False
    explanation: str | None = None
    model: str | None = None
    notice: str | None = None

    @model_validator(mode="after")
    def consistent(self):
        if self.generated != bool(self.explanation and self.model):
            raise ValueError("Model provenance is inconsistent")
        a = self.analysis
        if a is None:
            if self.rows:
                raise ValueError("Rows require a numeric contract")
            return self
        if a.truncated:
            raise ValueError("Never visualize or export an incomplete dataset")
        if self.source == "postgres" and a.records:
            raise ValueError("Only live ERP answers may carry deep links")
        if len(self.rows) != len(a.values) or len(self.rows) != len(a.row_sources):
            raise ValueError("Expected matching count of display rows, typed rows and source sets")
        for r, v, ids in zip(self.rows, a.values, a.row_sources, strict=True):
            if len(r) != len(self.columns) or len(v) != len(r):
                raise ValueError("Inconsistent row width")
            if any(not 0 <= i < len(a.records) for i in ids):
                raise ValueError("Unknown record reference")
        return self


class Answer(Result):
    session_id: SessionID
    latency_ms: float
