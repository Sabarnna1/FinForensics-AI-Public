from math import isclose, isfinite
from datetime import date
from decimal import Decimal
from typing import Literal
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FIELDS = {
    "revenue": "Net operating revenue", "profit": "Reported profit after tax",
    "continuing_profit": "Profit from continuing operations",
    "operating_cash_flow": "Cash flow from operations", "receivables": "Net trade receivables",
    "inventory": "Inventories", "cost_of_sales": "Cost of sales including D&A",
    "total_expenses": "Total expenses", "finance_cost": "Finance costs",
    "sga": "SG&A / coursework other expenses", "depreciation": "Depreciation and amortisation",
    "total_assets": "Total assets", "current_assets": "Total current assets",
    "ppe": "Net tangible assets (PPE)", "intangibles": "Intangible assets",
    "cwip": "Capital work in progress", "noncurrent_investments": "Non-current investments",
    "current_liabilities": "Total current liabilities", "long_term_debt": "Long-term borrowings",
    "short_term_debt": "Short-term borrowings", "debt": "Total interest-bearing debt",
    "equity": "Total equity including non-controlling interest",
    "reported_pbt": "Reported profit before tax", "tax_expense": "Total tax expense",
    "trade_payables": "Trade payables",
    "total_liabilities_equity": "Total liabilities and equity",
    "noncurrent_assets": "Total non-current assets",
    "opening_cash": "Opening cash and cash equivalents",
    "closing_cash": "Closing cash and cash equivalents",
    "cash_change": "Reported change in cash and cash equivalents",
    "noncurrent_liabilities": "Total non-current liabilities",
    "total_liabilities": "Total liabilities excluding equity",
    "owners_equity": "Equity attributable to owners",
    "minority_interest": "Non-controlling interest",
    "retained_earnings": "Retained earnings",
    "reserves_and_surplus": "Reserves and surplus (disclosure only)",
    "reported_ebit": "Reported EBIT",
}
SIGNED = {"profit", "continuing_profit", "operating_cash_flow", "equity", "reported_pbt", "tax_expense", "cash_change",
          "owners_equity", "minority_interest", "retained_earnings", "reserves_and_surplus", "reported_ebit"}
METADATA = ["symbol", "company", "universe", "sector", "fiscal_year", "basis", "source"]
OPTIONAL_METADATA = ["currency", "unit", "end_month", "restated", "fiscal_start", "fiscal_end"]
COLUMNS = [*METADATA, *OPTIONAL_METADATA, *FIELDS]
UNITS = {"units": 1e-7, "thousands": 1e-4, "lakhs": .01, "millions": .1, "crores": 1, "billions": 100}
Unit = Literal["units", "thousands", "lakhs", "millions", "crores", "billions"]
AmountIssue = Literal["non_finite", "invalid_input", "missing_formula_cache"]
WORKBOOK_VINTAGE_WARNING = "Some source exhibits identify the period as restated. Check that their vintages match."
MERGED_VINTAGE_WARNING = "Restatement markers differ between merged sources. Confirm that all amounts use the intended filing version."
DocumentedField = Literal["cash_interest_paid_total", "cash_interest_paid_in_cfo", "cash_taxes_in_cfo",
                          "contract_assets", "trade_receivables_gross", "receivables_over_six_months"]
DOCUMENTED_FIELDS: dict[DocumentedField, str] = {
    "cash_interest_paid_total": "Total cash interest paid",
    "cash_interest_paid_in_cfo": "Cash interest paid within operating cash flow",
    "cash_taxes_in_cfo": "Net cash income taxes within operating cash flow",
    "contract_assets": "Contract assets",
    "trade_receivables_gross": "Gross trade receivables before allowances",
    "receivables_over_six_months": "Gross receivables aged more than six months",
}


def non_finite_amount(value):
    if isinstance(value, str):
        value = value.strip()
        if not value or "," in value:
            return False
    try:
        return not isfinite(float(value))
    except OverflowError:
        return True
    except (TypeError, ValueError):
        return False


def number(value):
    if value is None or isinstance(value, str) and not value.strip():
        return None
    if isinstance(value, bool):
        raise ValueError("Expected a monetary amount")
    if isinstance(value, str):
        value = value.strip()
        if value.startswith("(") and value.endswith(")"):
            value = "-" + value[1:-1]
        if "," in value and not re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[+-]?\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?", value):
            raise ValueError("Invalid thousands grouping")
        value = value.replace(",", "")
        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?", value):
            raise ValueError("Expected a monetary amount or a blank")
    try:
        amount = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Expected a monetary amount") from exc
    if not isfinite(amount) or abs(amount) > 1e15:
        raise ValueError("Amount must be finite and at most 10^15")
    if amount == 0 and isinstance(value, str) and re.search(r"[1-9]", re.split(r"[Ee]", value, maxsplit=1)[0]):
        raise ValueError("A nonzero amount is too small to represent")
    return amount


def normalize_amount(raw, unit):
    amount = number(raw * UNITS[unit])
    if amount == 0 and raw != 0:
        raise ValueError("A nonzero amount is too small after unit conversion")
    return amount


def same_amount(left, right):
    # The relative tolerance accommodates unit conversion, without treating a small value as zero.
    return isclose(left, right, rel_tol=1e-12, abs_tol=0)


def different_exact_period(left, right):
    return any(a is not None and b is not None and a != b for a, b in (
        (left.fiscal_start, right.fiscal_start), (left.fiscal_end, right.fiscal_end)))


class DocumentedAmount(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    raw: float
    unit: Unit
    reference: str = Field(min_length=1, max_length=500, description="Exact source and note, page or cell for this reporting period")

    @field_validator("raw", mode="before", json_schema_input_type=float | str)
    @classmethod
    def validate_raw(cls, raw):
        amount = number(raw)
        if amount is None:
            raise ValueError("Enter a reported amount or leave the documented input absent")
        return amount

    @model_validator(mode="after")
    def validate_normalization(self):
        normalize_amount(self.raw, self.unit)
        return self

    @property
    def crores(self):
        return self.raw * UNITS[self.unit]

    def decimal_crores(self):
        return Decimal(str(self.raw)) * Decimal(str(UNITS[self.unit]))


class SourceCell(BaseModel):
    file: str
    sheet: str
    cell: str
    label: str
    unit: Unit
    raw: float | None = Field(default=None, allow_inf_nan=False)
    raw_value: str | None = None


class StatementObservation(BaseModel):
    statement: Literal["Balance sheet", "Profit and loss", "Cash flow"]
    source: SourceCell
    reason: str | None = None


class MarketEquity(BaseModel):
    value: float = Field(gt=0, le=1e15)
    as_of: date
    source: str = Field(min_length=1, max_length=2000)


class Statement(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    fiscal_year: int = Field(ge=1900, le=2199)
    basis: Literal["Consolidated", "Standalone"]
    source: str = Field(min_length=1, max_length=2000)
    amounts: dict[str, float | None] = Field(default_factory=dict)
    amount_issues: dict[str, AmountIssue] = Field(default_factory=dict)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    end_month: int | None = Field(default=None, ge=1, le=12)
    fiscal_start: date | None = Field(default=None, exclude_if=lambda value: value is None)
    fiscal_end: date | None = Field(default=None, exclude_if=lambda value: value is None)
    restated: bool = False
    provenance: dict[str, SourceCell] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    observations: list[StatementObservation] = Field(default_factory=list)
    market_equity: MarketEquity | None = None
    documented_inputs: dict[DocumentedField, DocumentedAmount | None] = Field(default_factory=dict, exclude_if=lambda value: not value)

    @model_validator(mode="before")
    @classmethod
    def mark_non_finite_amounts(cls, data):
        if not isinstance(data, dict) or not isinstance(data.get("amounts"), dict):
            return data
        amounts = data["amounts"]
        invalid = {key for key, value in amounts.items() if non_finite_amount(value)}
        if not invalid:
            return data
        issues = data.get("amount_issues", {})
        if not isinstance(issues, dict):
            return data
        return {**data, "amounts": {key: None if key in invalid else value for key, value in amounts.items()},
                "amount_issues": {**issues, **dict.fromkeys(invalid, "non_finite")}}

    @property
    def series(self):
        return f"{self.basis}:{self.currency}"

    @property
    def period_key(self):
        return self.series, self.fiscal_year

    @model_validator(mode="after")
    def validate_period_scope(self):
        if self.fiscal_end is not None:
            if self.fiscal_end.year != self.fiscal_year or self.end_month not in (None, self.fiscal_end.month):
                raise ValueError("The fiscal end date must match the fiscal year and closing month")
            self.end_month = self.fiscal_end.month
        if self.fiscal_start is not None and (self.fiscal_end is None or self.fiscal_start > self.fiscal_end):
            raise ValueError("A fiscal start date requires a fiscal end date on or after it")
        if self.market_equity and (self.market_equity.as_of.year != self.fiscal_year or
                                   self.end_month is None or self.market_equity.as_of.month != self.end_month):
            raise ValueError("Market equity needs a source and an as-of date in the confirmed fiscal closing month")
        return self

    @model_validator(mode="after")
    def validate_input_evidence(self):
        if any(field not in FIELDS or self.amounts.get(field) is not None for field in self.amount_issues):
            raise ValueError("An input issue requires an unavailable canonical amount")
        for field, item in self.documented_inputs.items():
            if item is not None and item.raw < 0 and field != "cash_taxes_in_cfo":
                raise ValueError(f"{DOCUMENTED_FIELDS[field]} must be a nonnegative reported amount")
        total = self.documented_inputs.get("cash_interest_paid_total")
        operating = self.documented_inputs.get("cash_interest_paid_in_cfo")
        if total is not None and operating is not None and operating.decimal_crores() > total.decimal_crores():
            raise ValueError("Cash interest within operating cash flow cannot exceed total cash interest paid")
        return self

    @field_validator("amounts", mode="before", json_schema_input_type=dict[str, float | str | None])
    @classmethod
    def validate_amounts(cls, amounts):
        if not isinstance(amounts, dict):
            raise ValueError("Provide amounts by financial field")
        cleaned = {}
        for field, raw in amounts.items():
            if field not in FIELDS:
                raise ValueError(f"Unknown financial field {field}")
            value = number(raw)
            if value is not None and value < 0 and field not in SIGNED:
                raise ValueError(f"{FIELDS[field]} must be non-negative")
            cleaned[field] = value
        return cleaned


class DigitSample(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    source: str = Field(min_length=1, max_length=500)
    eligible: bool = False
    fiscal_year: int | None = Field(default=None, ge=1900, le=2199)
    basis: Literal["Consolidated", "Standalone"] | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    unit: Unit | None = None
    population: str | None = Field(default=None, max_length=100)
    independent_across_years: bool = False
    values: list[float | None] = Field(min_length=1, max_length=20000)
    non_finite_count: int = Field(default=0, ge=0, le=20000)

    @model_validator(mode="before")
    @classmethod
    def mark_non_finite_values(cls, data):
        if not isinstance(data, dict) or not isinstance(data.get("values"), list):
            return data
        invalid = [non_finite_amount(value) for value in data["values"]]
        if not any(invalid):
            return data
        return {**data, "values": [None if bad else value for value, bad in zip(data["values"], invalid)],
                "non_finite_count": sum(invalid)}

    @field_validator("values", mode="before", json_schema_input_type=list[float | str | None])
    @classmethod
    def validate_values(cls, values):
        if not isinstance(values, list) or len(values) > 20000:
            raise ValueError("Provide at most 20,000 observations")
        return [number(value) for value in values]

    @model_validator(mode="after")
    def validate_annual_scope(self):
        if self.fiscal_year is not None and (not self.basis or not self.currency):
            raise ValueError("An annual digit sample requires its reporting basis and currency")
        if self.non_finite_count > self.values.count(None):
            raise ValueError("The non-finite count must fit within excluded values")
        return self


class CompanyCase(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    company: str = Field(min_length=1, max_length=160)
    symbol: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9&._-]{0,29}$")
    universe: Literal["Listed", "IPO"]
    sector: str = Field(default="Unknown", max_length=100)
    company_type: Literal["unclassified", "public_manufacturing", "nonfinancial_nonmanufacturing", "financial"] = "unclassified"
    altman_variant: Literal["fal", "original", "nonmanufacturing"] | None = None
    statements: list[Statement] = Field(min_length=1)
    sample: DigitSample | None = None
    samples: list[DigitSample] = Field(default_factory=list)

    @field_validator("symbol")
    @classmethod
    def uppercase_symbol(cls, value):
        return value.upper()

    @field_validator("sector", mode="before")
    @classmethod
    def default_sector(cls, value):
        return value.strip() or "Unknown" if isinstance(value, str) else ("Unknown" if value is None else value)

    @model_validator(mode="after")
    def unique_years(self):
        keys = {row.period_key for row in self.statements}
        if len(keys) != len(self.statements):
            raise ValueError("Each fiscal year may appear once per reporting basis and currency")
        sample_keys = {(f"{sample.basis}:{sample.currency}", sample.fiscal_year) for sample in self.samples}
        if len(sample_keys) != len(self.samples) or not sample_keys <= keys:
            raise ValueError("Each annual digit sample must match a distinct saved fiscal year and reporting series")
        return self
