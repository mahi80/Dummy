"""The synthetic world: the data the mocked systems of truth hold.

Everything here is invented. Identifiers use formats that cannot collide with
real ones (SIMPAN..., +91-00000-...), and no record describes a real person.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass
class Txn:
    date: str
    amount: float
    kind: str  # "credit" | "debit"
    narration: str


@dataclass
class BankLoan:
    loan_id: str
    product: str
    sanctioned: float
    outstanding: float
    max_dpd_12m: int
    status: str  # "active" | "closed" | "npa"


@dataclass
class Customer:
    customer_id: str
    name: str
    dob: str
    mobile: str
    pan: str
    village: str
    district: str
    state: str
    customer_since: str
    kyc_status: str
    kyc_last_updated: str
    kyc_risk: str  # "low" | "medium" | "high"
    farmer_id: str | None
    account_no: str
    transactions: list[Txn] = field(default_factory=list)
    loans: list[BankLoan] = field(default_factory=list)
    sector: str = "crop_farming"
    # "seeded" customers come with the world; "onboarded" ones were opened by an application.
    origin: str = "seeded"
    profile: str | None = None  # the synthetic profile an onboarded customer was drawn from


@dataclass
class CkycRecord:
    ckyc_id: str
    pan: str
    name: str
    dob: str
    address: str
    last_updated: str


@dataclass
class BureauReport:
    report_id: str
    pan: str
    score: int
    active_loans: int
    total_outstanding: float
    max_dpd_24m: int
    written_off_24m: bool
    enquiries_6m: int


@dataclass
class Parcel:
    survey_no: str
    area_acres: float
    tenure: str  # "owner" | "tenant"
    encumbered: bool


@dataclass
class LandRecord:
    farmer_id: str
    owner_name: str
    state: str
    district: str
    village: str
    parcels: list[Parcel]


@dataclass
class CropSown:
    farmer_id: str
    season: str  # "rabi" | "kharif" | "annual"
    year: int
    crop: str
    area_acres: float


@dataclass
class GstFiling:
    period: str  # "2026-11"
    turnover: float
    filed_on_time: bool


@dataclass
class Business:
    """A borrower's business: its GST registration and its Udyam (MSME) registration."""

    pan: str
    legal_name: str
    trade_name: str
    activity: str
    started_on: str
    gstin: str | None  # None: not registered for GST
    gst_status: str = "Active"
    filings: list[GstFiling] = field(default_factory=list)
    udyam_no: str | None = None
    udyam_category: str | None = None  # "Micro" | "Small" | "Medium"


@dataclass
class World:
    """State of every mocked system of truth. The systems mutate it in place."""

    business_date: date
    customers: dict[str, Customer] = field(default_factory=dict)
    ckyc: dict[str, CkycRecord] = field(default_factory=dict)  # by PAN
    watchlist: set[str] = field(default_factory=set)  # PANs on the negative list
    bureau: dict[str, BureauReport] = field(default_factory=dict)  # by PAN
    land: dict[str, LandRecord] = field(default_factory=dict)  # by farmer ID
    businesses: dict[str, Business] = field(default_factory=dict)  # by PAN
    crops: dict[str, list[CropSown]] = field(default_factory=dict)  # by farmer ID
    scale_of_finance: dict[tuple[str, str, str], int] = field(default_factory=dict)
    # Farmer IDs for which the land-records rail answers 503, to rehearse an outage.
    land_outages: set[str] = field(default_factory=set)
    booked_loans: dict[str, dict] = field(default_factory=dict)  # loan system, by loan ID
    disbursals: dict[str, dict] = field(default_factory=dict)  # core banking, by loan ID
    # Weather by district for the running season (India Meteorological Department style).
    rainfall: dict[str, dict] = field(default_factory=dict)
    # Persona name -> customer ID, for the scripted demo cases.
    personas: dict[str, str] = field(default_factory=dict)
