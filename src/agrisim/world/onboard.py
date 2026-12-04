"""Opening a customer for someone who applies through the chat.

A real bank would find the applicant by PAN in its customer file, or open a new
customer after KYC. Here every system of truth is synthetic, so when a PAN is not
known yet the simulator draws a whole profile for it: a savings account with a
year of history, a credit bureau report, a central KYC record, and land and crop
records that agree with what the applicant said. The same PAN always draws the
same profile, so a demo can be repeated.

A few demo PANs pin a profile, so each outcome can be shown on purpose.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import date

from agrisim.world.generator import (
    BASE_SCALE_OF_FINANCE,
    FIRST_NAMES,
    GEOGRAPHY,
    STATE_OF,
    _transactions,
    months_before,
)
from agrisim.world.model import (
    BankLoan,
    BureauReport,
    Business,
    CkycRecord,
    CropSown,
    Customer,
    GstFiling,
    LandRecord,
    Parcel,
    Txn,
    World,
)

BUSINESS_SECTORS = ("sme", "kirana", "micro_enterprise")
# What one animal or bird brings in a year, in rupees. Invented for the simulation.
UNIT_INCOME = {"cows": 45_000, "buffaloes": 55_000, "layer birds": 450, "broiler birds": 300}
STATE_CODE = {"Madhya Pradesh": "23", "Uttar Pradesh": "09", "Maharashtra": "27"}
GST_THRESHOLD = 2_000_000  # turnover above which a shop or small business registers for GST


def _steady_credits(
    rng: random.Random, today: date, annual: float, narration: str, festive: bool
) -> list[Txn]:
    """A year of monthly credits, a little higher around Diwali for a shop."""
    txns = []
    for months_ago in range(12, 0, -1):
        day = months_before(today, months_ago, rng.randint(1, 9))
        lift = 1.35 if festive and day.month in (10, 11) else 1.0
        amount = round(annual / 12 * lift * rng.uniform(0.93, 1.07), -2)
        txns.append(Txn(day.isoformat(), amount, "credit", narration))
        spend = round(annual / 12 * rng.uniform(0.6, 0.8), -2)
        paid = months_before(today, months_ago, rng.randint(15, 26)).isoformat()
        txns.append(Txn(paid, spend, "debit", "SUPPLIER PAYMENT"))
    return sorted(txns, key=lambda t: t.date)


@dataclass(frozen=True)
class Profile:
    label: str
    score: int | None  # None: no credit history
    max_dpd_24m: int = 0
    written_off: bool = False
    enquiries_6m: int = 1
    vintage_months: int = 84
    income_factor: float = 1.3  # yearly inflows against what the land typically earns
    active_months: int = 11
    seasonal: bool = True
    kyc_risk: str = "low"
    kyc_updated_months_ago: int = 24
    in_ckyc: bool = True
    watchlisted: bool = False
    land_in_relative_name: bool = False
    encumbered: bool = False
    prior_bank_dpd: int | None = 0
    gst_on_time: float = 1.0  # share of GST returns filed by the due date
    udyam: bool = True  # registered on Udyam, for a business


PROFILES: dict[str, Profile] = {
    "excellent": Profile(
        "Excellent: CIBIL 790, long relationship, clean record",
        790,
        vintage_months=120,
        income_factor=1.6,
    ),
    "good": Profile("Good: CIBIL 745, regular account", 745, vintage_months=60),
    "borderline": Profile(
        "Borderline: CIBIL 668, late payments, irregular inflows",
        668,
        max_dpd_24m=28,
        enquiries_6m=4,
        vintage_months=20,
        income_factor=0.8,
        active_months=6,
    ),
    "thin": Profile(
        "New to credit: no CIBIL history, new to the bank",
        None,
        vintage_months=8,
        income_factor=0.7,
        active_months=7,
        prior_bank_dpd=None,
    ),
    "land-relative": Profile(
        "Land recorded in a relative's name", 752, vintage_months=70, land_in_relative_name=True
    ),
    "kyc-missing": Profile("No central KYC record", 735, vintage_months=36, in_ckyc=False),
    "write-off": Profile(
        "Decline: CIBIL 548 with a write-off",
        548,
        max_dpd_24m=180,
        written_off=True,
        enquiries_6m=6,
        vintage_months=40,
        income_factor=0.9,
    ),
    "watchlist": Profile("Decline: on the negative list", 720, vintage_months=30, watchlisted=True),
    "steady": Profile(
        "Salaried-style steady monthly income, CIBIL 760",
        760,
        vintage_months=90,
        seasonal=False,
        active_months=12,
    ),
    "business-weak": Profile(
        "Business: GST turnover well below what was declared, late GST returns, no Udyam",
        705,
        vintage_months=14,
        income_factor=0.6,
        gst_on_time=0.5,
        udyam=False,
        enquiries_6m=3,
    ),
}

# PANs in the official format (five letters, four digits, a letter) that pin a profile.
DEMO_PANS: dict[str, str] = {
    "AAAPA1111A": "excellent",
    "BBBPB2222B": "good",
    "CCCPC3333C": "borderline",
    "DDDPD4444D": "thin",
    "EEEPE5555E": "land-relative",
    "FFFPF6666F": "kyc-missing",
    "GGGPG7777G": "write-off",
    "HHHPH8888H": "watchlist",
    "JJJPJ9999J": "steady",
    "KKKPK1234K": "business-weak",
}

# Any other PAN draws one of these, weighted towards ordinary good borrowers.
_DRAW = (("excellent", 25), ("good", 45), ("borderline", 14), ("thin", 8), ("land-relative", 4),
         ("steady", 4))  # fmt: skip


def profile_for(pan: str) -> str:
    if pan in DEMO_PANS:
        return DEMO_PANS[pan]
    rng = random.Random(_seed(pan))
    names, weights = zip(*_DRAW, strict=True)
    return rng.choices(names, weights)[0]


def _seed(pan: str) -> int:
    return int(hashlib.sha256(pan.encode()).hexdigest()[:12], 16)


def find_by_pan(world: World, pan: str) -> Customer | None:
    return next((c for c in world.customers.values() if c.pan == pan), None)


def open_customer(world: World, details: dict) -> tuple[Customer, bool]:
    """Find the customer by PAN, or open one with a synthetic history.

    Returns the customer and whether it was opened now. `details` holds what the
    applicant typed: name, mobile, pan, district, sector, and for farm products
    the crop and acres.
    """
    pan = details["pan"].upper()
    known = find_by_pan(world, pan)
    if known is not None:
        return known, False

    key = profile_for(pan)
    profile = PROFILES[key]
    rng = random.Random(_seed(pan))
    today = world.business_date
    n = max((int(c.customer_id.split("-")[1]) for c in world.customers.values()), default=0) + 1
    district = details.get("district") or "Sehore"
    state = STATE_OF.get(district, "Madhya Pradesh")
    village = rng.choice(GEOGRAPHY.get(state, {}).get(district, ("Rampura",)))
    name = details["name"]
    acres = float(details.get("acres") or round(rng.uniform(2.5, 6.0), 1))
    crop = details.get("crop") or "wheat"
    per_acre = BASE_SCALE_OF_FINANCE.get(crop, 22_000)
    # What the farm earns in a year, roughly three times the crop's input cost per acre.
    annual_inflow = round(per_acre * 3.2 * acres * profile.income_factor, -3)
    dob = date(rng.randint(1966, 1998), rng.randint(1, 12), rng.randint(1, 28)).isoformat()
    kyc_updated = months_before(today, profile.kyc_updated_months_ago, 15).isoformat()
    sector = details.get("sector") or "crop_farming"
    farmer_id = f"FRM-{n:04d}" if sector == "crop_farming" else None

    transactions = _transactions(rng, today, annual_inflow, profile.active_months)
    declared = float(details.get("annual_turnover") or 0)
    if sector == "dairy_poultry":
        kind = details.get("unit_kind") or "cows"
        units = float(details.get("units") or 5)
        annual_inflow = round(UNIT_INCOME.get(kind, 45_000) * units * profile.income_factor, -3)
        milk = kind in ("cows", "buffaloes")
        narration = "MILK SOCIETY PAYMENT" if milk else "BIRD SALE PROCEEDS"
        transactions = _steady_credits(rng, today, annual_inflow, narration, festive=False)
    elif sector in BUSINESS_SECTORS:
        declared = declared or 1_200_000.0
        annual_inflow = round(declared * 0.85 * profile.income_factor, -3)
        transactions = _steady_credits(
            rng, today, annual_inflow, "UPI SETTLEMENT", festive=sector == "kirana"
        )
    elif not profile.seasonal:
        # Even monthly credits instead of two harvest months.
        transactions = [t for t in transactions if t.kind == "debit"]
        for months_ago in range(12, 0, -1):
            day = months_before(today, months_ago, rng.randint(1, 7))
            amount = round(annual_inflow / 12 * rng.uniform(0.95, 1.05), -2)
            transactions.append(Txn(day.isoformat(), amount, "credit", "MONTHLY CREDIT"))
        transactions.sort(key=lambda t: t.date)

    customer = Customer(
        customer_id=f"CUST-{n:04d}",
        name=name,
        dob=dob,
        mobile=details.get("mobile") or f"+91-00000-{n:05d}",
        pan=pan,
        village=village,
        district=district,
        state=state,
        customer_since=months_before(today, profile.vintage_months, 10).isoformat(),
        kyc_status="verified",
        kyc_last_updated=kyc_updated,
        kyc_risk=profile.kyc_risk,
        farmer_id=farmer_id,
        account_no=f"SB{n:08d}",
        transactions=transactions,
        sector=sector,
        origin="onboarded",
        profile=key,
    )
    if profile.prior_bank_dpd is not None and profile.vintage_months >= 24:
        customer.loans.append(
            BankLoan(f"KCC-OLD-{n:04d}", "crop-loan", 60_000, 0, profile.prior_bank_dpd, "closed")
        )
    world.customers[customer.customer_id] = customer

    if profile.in_ckyc:
        world.ckyc[pan] = CkycRecord(f"CKYC{n:010d}", pan, name, dob,
                                     f"{village}, {district}, {state}", kyc_updated)  # fmt: skip
    if profile.watchlisted:
        world.watchlist.add(pan)
    if profile.score is not None:
        world.bureau[pan] = BureauReport(
            report_id=f"BRN-{n:06d}",
            pan=pan,
            score=profile.score,
            active_loans=rng.randint(0, 2),
            total_outstanding=float(rng.choice((0, 25_000, 60_000, 140_000))),
            max_dpd_24m=profile.max_dpd_24m,
            written_off_24m=profile.written_off,
            enquiries_6m=profile.enquiries_6m,
        )
    if farmer_id:
        surname = name.split()[-1]
        owner = f"{rng.choice(FIRST_NAMES)} {surname}" if profile.land_in_relative_name else name
        world.land[farmer_id] = LandRecord(
            farmer_id, owner, state, district, village,
            [Parcel(f"{rng.randint(10, 499)}/{rng.randint(1, 9)}", acres, "owner",
                    profile.encumbered)],
        )  # fmt: skip
        world.crops[farmer_id] = [CropSown(farmer_id, "rabi", today.year, crop, acres)]
    if sector in BUSINESS_SECTORS:
        world.businesses[pan] = _business(
            rng, today, pan, name, state, details, sector, declared, profile
        )
    return customer, True


def _business(
    rng: random.Random,
    today: date,
    pan: str,
    name: str,
    state: str,
    details: dict,
    sector: str,
    declared: float,
    profile: Profile,
) -> Business:
    """The applicant's GST and Udyam records, drawn to fit what they declared and the profile."""
    actual = declared * profile.income_factor
    registered = sector == "sme" or actual >= GST_THRESHOLD
    filings = []
    if registered:
        for months_ago in range(12, 0, -1):
            period = months_before(today, months_ago)
            lift = 1.35 if sector == "kirana" and period.month in (10, 11) else 1.0
            filings.append(
                GstFiling(
                    period=period.isoformat()[:7],
                    turnover=round(actual / 12 * lift * rng.uniform(0.9, 1.1), -2),
                    filed_on_time=rng.random() < profile.gst_on_time,
                )
            )
    code = STATE_CODE.get(state, "23")
    activity = {"kirana": "Retail trade: grocery", "sme": "Manufacturing and trading",
                "micro_enterprise": "Services"}[sector]  # fmt: skip
    return Business(
        pan=pan,
        legal_name=name,
        trade_name=details.get("business_name") or f"{name.split()[-1]} Enterprises",
        activity=details.get("activity") or activity,
        started_on=months_before(today, profile.vintage_months + 6, 1).isoformat(),
        gstin=f"{code}{pan}1Z{rng.randint(1, 9)}" if registered else None,
        filings=filings,
        udyam_no=(
            f"UDYAM-{code}-{rng.randint(10, 99):02d}-{rng.randint(1, 9999999):07d}"
            if profile.udyam
            else None
        ),
        udyam_category="Micro" if actual < 50_000_000 else "Small",
    )
