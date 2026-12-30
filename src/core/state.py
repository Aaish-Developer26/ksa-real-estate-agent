"""Defines the LangGraph master state as a hierarchy of Pydantic models."""

from __future__ import annotations

import operator
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field


class RawListing(BaseModel):
    """An unvalidated listing as scraped from a data source.

    All fields are optional because source data is dirty, bilingual,
    and inconsistently formatted prior to cleaning.

    Attributes:
        listing_id: Source-provided unique identifier, if any.
        source_url: URL the listing was scraped from.
        raw_title: Listing title, may be Arabic or English.
        raw_price: Unparsed price string (e.g. "1,500,000 SAR" or "١٥٠٠٠٠٠").
        raw_area: Unparsed area string (e.g. "250 م²" or "250 sqm").
        raw_location: District or area name, any language.
        raw_property_type: Unnormalized property type string.
        raw_description: Free-text listing description.
        is_waqf: Whether the source flagged this property as Waqf.
        scraped_at: ISO 8601 timestamp of when the listing was scraped.
        ad_licence_number: Advertisement licence number as shown in the
            listing text (after "license" / "ترخيص"); stored as text, never
            verified.
        portal: Source portal of a live listing ("bayut", "aqar", …).
        price_source: Where the price came from in the search result
            ("title" or "snippet"); None for demo data.
        area_source: Where the area came from ("title" or "snippet").
        area_issue: Why an area was not trusted (e.g. "sqft_suspect").
    """

    listing_id: str | None = None
    source_url: str | None = None
    raw_title: str | None = None
    raw_price: str | None = None
    raw_area: str | None = None
    raw_location: str | None = None
    raw_property_type: str | None = None
    raw_description: str | None = None
    is_waqf: bool = False
    scraped_at: str | None = None
    ad_licence_number: str | None = None
    portal: str | None = None
    price_source: Literal["title", "snippet"] | None = None
    area_source: Literal["title", "snippet"] | None = None
    area_issue: str | None = None


class CleanedListing(BaseModel):
    """A listing that has passed normalization and strict schema validation.

    Attributes:
        listing_id: Unique listing identifier.
        source_url: URL the listing was scraped from.
        title_en: English-normalized listing title.
        price_sar: Listing price in Saudi Riyal.
        area_sqm: Listing area in square meters.
        price_per_sqm: Computed price per square meter (price_sar / area_sqm).
        district: Standardized district name.
        property_type: Normalized property type category.
        is_waqf: Whether the property is flagged as Waqf.
        normalized_at: ISO 8601 timestamp of when normalization occurred.
        portal: Source portal of a live listing (None for demo data).
        price_source: Where the price came from in the search result.
        area_source: Where the area came from in the search result.
        is_price_outlier: Price/m² is a robust outlier within its district
            in this run (flagged, not dropped; never an "undervalued" pick).
        outlier_reason: Why the listing was flagged as an outlier.
        ad_licence_number: Advertisement licence number as shown in the
            listing text (unverified text; check it with REGA).
    """

    listing_id: str
    source_url: str = ""
    title_en: str = ""
    price_sar: float = 0.0
    area_sqm: float = 0.0
    price_per_sqm: float = 0.0
    district: str
    property_type: Literal[
        "villa", "apartment", "compound", "land", "commercial", "other"
    ]
    is_waqf: bool = False
    normalized_at: str = ""
    portal: str | None = None
    price_source: Literal["title", "snippet"] | None = None
    area_source: Literal["title", "snippet"] | None = None
    is_price_outlier: bool = False
    outlier_reason: str | None = None
    ad_licence_number: str | None = None


class ComplianceFlag(BaseModel):
    """A regulatory or statistical compliance flag raised against a listing.

    Attributes:
        listing_id: The listing this flag applies to.
        flag_type: The category of compliance issue detected.
        severity: The severity level of the flag.
        description: Human-readable explanation of the flag.
        flagged_at: ISO 8601 timestamp of when the flag was raised.
    """

    listing_id: str
    flag_type: Literal[
        "waqf_property",
        "price_outlier",
        "area_outlier",
        "duplicate_listing",
        "vat_applicable",
    ]
    severity: Literal["low", "medium", "high", "critical"]
    description: str
    flagged_at: str


class AgentState(BaseModel):
    """Root LangGraph state passed between all pipeline nodes.

    List fields annotated with ``operator.add`` accumulate across node
    invocations (append semantics); plain fields use last-write semantics.

    Attributes:
        run_id: Unique identifier for this pipeline run.
        created_at: ISO 8601 timestamp of when the run was created.
        current_phase: Name of the pipeline phase currently executing.
        errors: Accumulated structured error records from any node.
        raw_listings: Accumulated raw listings from the Sourcing Agent.
        cleaned_listings: Accumulated cleaned listings from the Cleaning Agent.
        district_benchmarks: District → median price/m² of its non-outlier
            listings (``quant_tools.district_benchmarks``), only districts
            with enough listings.
        benchmark_listing_counts: District → how many listings its
            benchmark median uses.
        undervalued_threshold_pct: The ``UNDERVALUED_DISCOUNT`` the run used.
        undervalued_listing_ids: Undervalued listing ids, decided in code
            (largest discount first).
        analysis_summary: Fact-checked LLM commentary written from the
            computed numbers ("" when off, failed or rejected); shown only in
            the report's ANALYST COMMENTARY section.
        compliance_flags: Accumulated compliance flags from the Risk Agent.
        compliance_report: Final narrative compliance report.
        market_notes: Market-level notes that apply to every listing in the
            run (e.g. non-Saudi ownership zones), kept out of per-listing flags.
        investment_report: Final investment-grade due diligence report.
        use_mock_data: Per-run data mode — True sources the mock dataset,
            False runs live Brave searches.
        districts: Canonical districts the run is scoped to (empty = the
            /analyze fallback list).
        max_listings_per_district: Cap on sourced listings per district.
        data_funnel: Cleaning funnel — found, valid, dropped and dropped
            counts by reason.
        sourcing_report: What sourcing did — queries, results per query,
            search errors, parse/cap counts, outcome and reason (see
            ``src.agents.sourcing.report.SourcingReport.to_payload``).
    """

    run_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    use_mock_data: bool = True
    districts: list[str] = Field(default_factory=list)
    max_listings_per_district: int = 10
    data_funnel: dict[str, Any] = Field(default_factory=dict)
    sourcing_report: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    current_phase: str = "initialized"
    errors: Annotated[list[dict[str, str]], operator.add] = Field(
        default_factory=list
    )

    raw_listings: Annotated[list[RawListing], operator.add] = Field(
        default_factory=list
    )

    cleaned_listings: Annotated[list[CleanedListing], operator.add] = Field(
        default_factory=list
    )

    district_benchmarks: dict[str, float] = Field(default_factory=dict)
    benchmark_listing_counts: dict[str, int] = Field(default_factory=dict)
    undervalued_threshold_pct: float = 20.0
    undervalued_listing_ids: list[str] = Field(default_factory=list)
    analysis_summary: str = ""

    compliance_flags: Annotated[list[ComplianceFlag], operator.add] = Field(
        default_factory=list
    )
    compliance_report: str = ""
    market_notes: list[str] = Field(default_factory=list)

    investment_report: str = ""
