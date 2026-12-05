"""Seeded generator for the synthetic world.

`build_world` first creates nine scripted personas, one per path through the
crop-loan journey, then any number of random farmers for volume runs. The same
seed always yields the same world.
"""

from __future__ import annotations

import random
from datetime import date

from agrisim.config import BUSINESS_DATE
from agrisim.world.model import (
    BankLoan,
    BureauReport,
    CkycRecord,
    CropSown,
    Customer,
    LandRecord,
    Parcel,
    Txn,
    World,
)

FIRST_NAMES = (
    "Ramesh", "Sunita", "Mukesh", "Dinesh", "Vijay", "Santosh", "Geeta", "Prakash", "Anita",
    "Suresh", "Kavita", "Rajesh", "Meena", "Ashok", "Rekha", "Manoj", "Savita", "Mahesh",
    "Pushpa", "Lakshmi",
)  # fmt: skip
SURNAMES = (
    "Patel", "Jadhav", "Yadav", "Verma", "Thakur", "Pawar", "Kushwaha", "Mishra", "Singh",
    "Sharma", "Chouhan", "Shinde", "Tiwari", "Rajput", "Meena",
)  # fmt: skip

GEOGRAPHY: dict[str, dict[str, tuple[str, ...]]] = {
    "Madhya Pradesh": {
        "Sehore": ("Khedi", "Pipaliya", "Rampura"),
        "Vidisha": ("Sultanpur", "Bhagwanpur", "Barkheda"),
    },
    "Uttar Pradesh": {
        "Barabanki": ("Rasoolpur", "Fatehpur", "Devkali"),
        "Sitapur": ("Maholi", "Kamalapur", "Tikra"),
    },
    "Maharashtra": {
        "Nashik": ("Pimpalgaon", "Vadner", "Shirwade"),
        "Ahilyanagar": ("Rahuri", "Loni", "Belapur"),
    },
}
STATE_OF = {d: s for s, districts in GEOGRAPHY.items() for d in districts}

# Rupees per acre. Invented for the simulation: real scales of finance are set
# district by district by technical committees and differ from these.
BASE_SCALE_OF_FINANCE = {
    "wheat": 22_000,
    "gram": 16_000,
    "soybean": 20_000,
    "paddy": 28_000,
    "sugarcane": 70_000,
    "onion": 50_000,
}
DISTRICT_FACTOR = {
    "Sehore": 1.00,
    "Vidisha": 0.95,
    "Barabanki": 1.05,
    "Sitapur": 1.00,
    "Nashik": 1.10,
    "Ahilyanagar": 1.05,
}
RABI_CROPS = {
    "Sehore": ("wheat", "gram"),
    "Vidisha": ("wheat", "gram"),
    "Barabanki": ("wheat",),
    "Sitapur": ("wheat",),
    "Nashik": ("onion", "wheat"),
    "Ahilyanagar": ("onion", "wheat"),
}


def months_before(day: date, months: int, dom: int = 1) -> date:
    """The given day-of-month, `months` whole months before `day`."""
    index = day.year * 12 + (day.month - 1) - months
    return date(index // 12, index % 12 + 1, dom)


def _transactions(
    rng: random.Random, today: date, annual_inflow: float, active_months: int
) -> list[Txn]:
    """Twelve months of savings-account history with credits in `active_months` of them."""
    active = sorted(rng.sample(range(1, 13), active_months))
    harvest = set(active[:2])  # two crop-sale months carry most of the income
    other = [m for m in active if m not in harvest]
    txns: list[Txn] = []
    for months_ago in range(12, 0, -1):
        credit = 0.0
        if months_ago in harvest:
            credit = annual_inflow * 0.6 / len(harvest)
            narration = "MANDI SALE PROCEEDS"
        elif months_ago in other:
            credit = annual_inflow * 0.4 / len(other)
            narration = rng.choice(("MILK SOCIETY PAYMENT", "UPI CREDIT", "GOVT DBT"))
        if credit:
            credit = round(credit * rng.uniform(0.92, 1.08), -2)
            day = months_before(today, months_ago, rng.randint(3, 12))
            txns.append(Txn(day.isoformat(), credit, "credit", narration))
        spend = round(annual_inflow / 12 * rng.uniform(0.5, 0.8), -2)
        day = months_before(today, months_ago, rng.randint(14, 26))
        txns.append(Txn(day.isoformat(), spend, "debit", "CASH WITHDRAWAL"))
    return txns


def _add_farmer(
    world: World,
    rng: random.Random,
    n: int,
    *,
    name: str,
    district: str,
    village: str | None = None,
    acres: float,
    crop: str,
    vintage_months: int,
    kyc_risk: str = "low",
    kyc_updated_months_ago: int = 30,
    annual_inflow: float = 300_000,
    active_months: int = 11,
    bureau: dict | None = None,
    no_bureau: bool = False,
    prior_loan_dpd: int | None = 0,
    land_owner: str | None = None,
    encumbered: bool = False,
    sown_share: float = 1.0,
    has_farmer_id: bool = True,
    watchlisted: bool = False,
    land_outage: bool = False,
) -> Customer:
    today = world.business_date
    state = STATE_OF[district]
    village = village or rng.choice(GEOGRAPHY[state][district])
    pan = f"SIMPAN{n:04d}"
    farmer_id = f"FRM-{n:04d}" if has_farmer_id else None
    dob = date(rng.randint(1964, 1996), rng.randint(1, 12), rng.randint(1, 28)).isoformat()
    kyc_updated = months_before(today, kyc_updated_months_ago, 15).isoformat()

    customer = Customer(
        customer_id=f"CUST-{n:04d}",
        name=name,
        dob=dob,
        mobile=f"+91-00000-{n:05d}",
        pan=pan,
        village=village,
        district=district,
        state=state,
        customer_since=months_before(today, vintage_months, 10).isoformat(),
        kyc_status="verified",
        kyc_last_updated=kyc_updated,
        kyc_risk=kyc_risk,
        farmer_id=farmer_id,
        account_no=f"SB{n:08d}",
        transactions=_transactions(rng, today, annual_inflow, active_months),
    )
    if prior_loan_dpd is not None and vintage_months >= 24:
        npa = prior_loan_dpd > 90
        customer.loans.append(
            BankLoan(
                loan_id=f"KCC-OLD-{n:04d}",
                product="crop-loan",
                sanctioned=80_000,
                outstanding=80_000 if npa else 0,
                max_dpd_12m=prior_loan_dpd,
                status="npa" if npa else "closed",
            )
        )
    world.customers[customer.customer_id] = customer

    world.ckyc[pan] = CkycRecord(
        ckyc_id=f"CKYC{n:010d}",
        pan=pan,
        name=name,
        dob=dob,
        address=f"{village}, {district}, {state}",
        last_updated=kyc_updated,
    )
    if watchlisted:
        world.watchlist.add(pan)

    if not no_bureau:
        report = {
            "score": 760,
            "active_loans": 1,
            "total_outstanding": 45_000,
            "max_dpd_24m": 0,
            "written_off_24m": False,
            "enquiries_6m": 1,
        } | (bureau or {})
        world.bureau[pan] = BureauReport(report_id=f"BRN-{n:06d}", pan=pan, **report)

    if farmer_id:
        world.land[farmer_id] = LandRecord(
            farmer_id=farmer_id,
            owner_name=land_owner or name,
            state=state,
            district=district,
            village=village,
            parcels=[
                Parcel(
                    survey_no=f"{rng.randint(10, 499)}/{rng.randint(1, 9)}",
                    area_acres=acres,
                    tenure="owner",
                    encumbered=encumbered,
                )
            ],
        )
        world.crops[farmer_id] = [
            CropSown(farmer_id, "rabi", today.year, crop, round(acres * sown_share, 2))
        ]
        if land_outage:
            world.land_outages.add(farmer_id)
    return customer


def _add_personas(world: World, rng: random.Random) -> None:
    """Nine scripted farmers, one for each path the journey can take."""

    def persona(key: str, n: int, **spec: object) -> None:
        customer = _add_farmer(world, rng, n, **spec)  # type: ignore[arg-type]
        world.personas[key] = customer.customer_id

    # Clean on every count: decided and disbursed with no human touch.
    persona("green", 1, name="Ramesh Patel", district="Sehore", village="Khedi",
            acres=4.0, crop="wheat", vintage_months=114, annual_inflow=360_000,
            bureau={"score": 768})  # fmt: skip
    # Sound borrower, but the request is above the collateral-free cap.
    persona("amber-ticket", 2, name="Sunita Jadhav", district="Nashik", village="Vadner",
            acres=6.0, crop="onion", vintage_months=96, annual_inflow=900_000,
            bureau={"score": 781})  # fmt: skip
    # New to credit and new to the bank: the score lands in the grey zone.
    persona("amber-thin-file", 3, name="Mukesh Yadav", district="Barabanki", village="Devkali",
            acres=2.5, crop="wheat", vintage_months=9, annual_inflow=90_000, active_months=7,
            no_bureau=True, prior_loan_dpd=None)  # fmt: skip
    # The land stands in a relative's name.
    persona("amber-land-name", 4, name="Dinesh Verma", district="Vidisha", village="Barkheda",
            acres=5.0, crop="wheat", vintage_months=72, annual_inflow=320_000,
            land_owner="Kailash Verma", bureau={"score": 742})  # fmt: skip
    # On the bank's negative list: a hard stop.
    persona("decline-watchlist", 5, name="Vijay Thakur", district="Sitapur", village="Maholi",
            acres=3.0, crop="wheat", vintage_months=40, watchlisted=True)  # fmt: skip
    # A loan written off at another lender within two years: a hard stop.
    persona("decline-write-off", 6, name="Santosh Pawar", district="Ahilyanagar", village="Loni",
            acres=4.0, crop="onion", vintage_months=55, annual_inflow=260_000,
            bureau={"score": 540, "max_dpd_24m": 180, "written_off_24m": True})  # fmt: skip
    # Good borrower, but the land-records rail is down when the case runs.
    persona("rail-down", 7, name="Geeta Kushwaha", district="Sehore", village="Pipaliya",
            acres=3.0, crop="gram", vintage_months=84, annual_inflow=280_000,
            bureau={"score": 755}, land_outage=True)  # fmt: skip
    # Medium-risk customer whose periodic KYC update is overdue.
    persona("amber-kyc-due", 8, name="Prakash Mishra", district="Barabanki", village="Fatehpur",
            acres=3.0, crop="wheat", vintage_months=130, kyc_risk="medium",
            kyc_updated_months_ago=115, annual_inflow=300_000, bureau={"score": 749})  # fmt: skip
    # Asks for more than the land supports: approved at the eligible limit.
    persona("green-capped", 9, name="Anita Singh", district="Sitapur", village="Tikra",
            acres=3.0, crop="wheat", vintage_months=66, annual_inflow=310_000,
            bureau={"score": 772})  # fmt: skip


def _add_random_farmer(world: World, rng: random.Random, n: int) -> None:
    district = rng.choice(list(DISTRICT_FACTOR))
    name = f"{rng.choice(FIRST_NAMES)} {rng.choice(SURNAMES)}"
    relative = f"{rng.choice(FIRST_NAMES)} {name.split()[1]}"
    no_bureau = rng.random() < 0.15
    dpd_roll = rng.random()
    max_dpd = (
        0 if dpd_roll < 0.72 else rng.randint(1, 30) if dpd_roll < 0.92 else rng.randint(31, 150)
    )
    acres = round(rng.uniform(1.0, 8.0), 1)
    _add_farmer(
        world,
        rng,
        n,
        name=name,
        district=district,
        acres=acres,
        crop=rng.choice(RABI_CROPS[district]),
        vintage_months=rng.randint(6, 150),
        kyc_risk=rng.choices(("low", "medium", "high"), (80, 17, 3))[0],
        kyc_updated_months_ago=rng.randint(6, 110),
        annual_inflow=round(acres * rng.uniform(45_000, 110_000), -3),
        active_months=rng.randint(4, 12),
        no_bureau=no_bureau,
        bureau={
            "score": max(480, min(850, int(rng.gauss(725, 55)))),
            "max_dpd_24m": max_dpd,
            "written_off_24m": max_dpd > 120,
        },
        prior_loan_dpd=rng.choices((0, 15, 120), (88, 9, 3))[0],
        land_owner=relative if rng.random() < 0.08 else None,
        encumbered=rng.random() < 0.06,
        sown_share=rng.choice((1.0, 1.0, 1.0, 0.8, 0.6)),
        has_farmer_id=rng.random() > 0.05,
        watchlisted=rng.random() < 0.01,
    )


# Rabi-season rainfall as a share of the long-period average, and the longest dry spell.
# Invented: two districts are short of rain this season, so early warnings have
# something to find.
SEASON_RAINFALL = {
    "Sehore": (0.96, 9),
    "Vidisha": (0.91, 11),
    "Barabanki": (1.04, 6),
    "Sitapur": (0.58, 27),
    "Nashik": (0.88, 12),
    "Ahilyanagar": (0.64, 23),
}
NORMAL_RABI_MM = {"Madhya Pradesh": 62, "Uttar Pradesh": 48, "Maharashtra": 41}


def _rainfall(world: World) -> None:
    for district, (share, dry_spell) in SEASON_RAINFALL.items():
        normal = NORMAL_RABI_MM[STATE_OF[district]]
        world.rainfall[district] = {
            "district": district,
            "state": STATE_OF[district],
            "season": f"rabi {world.business_date.year}-{(world.business_date.year + 1) % 100:02d}",
            "normal_mm": normal,
            "actual_mm": round(normal * share),
            "percent_of_normal": round(share * 100),
            "longest_dry_spell_days": dry_spell,
            "as_of": world.business_date.isoformat(),
        }


def build_world(
    seed: int = 7, extra_customers: int = 0, business_date: date = BUSINESS_DATE
) -> World:
    rng = random.Random(seed)
    world = World(business_date=business_date)
    for district, factor in DISTRICT_FACTOR.items():
        for crop, base in BASE_SCALE_OF_FINANCE.items():
            world.scale_of_finance[(STATE_OF[district], district, crop)] = int(
                round(base * factor, -2)
            )
    _rainfall(world)
    _add_personas(world, rng)
    first = len(world.customers) + 1
    for n in range(first, first + extra_customers):
        _add_random_farmer(world, rng, n)
    return world
