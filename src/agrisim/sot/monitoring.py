"""Weather and crop-health data, for watching farm loans after payout.

Rainfall comes from the meteorological department by district; crop health from
satellite imagery of the borrower's land (a vegetation index, NDVI). Both are
simulated: the index follows the season's rainfall in the district, with a fixed
variation per farm so the same farm always reads the same.
"""

from __future__ import annotations

import hashlib

from agrisim.sot.errors import SotError
from agrisim.world.model import World

# A healthy rabi crop in December reads about 0.62 on the vegetation index.
NORMAL_NDVI = 0.62


class Monitoring:
    def __init__(self, world: World) -> None:
        self.world = world

    def rainfall(self, district: str) -> dict:
        found = next((r for d, r in self.world.rainfall.items() if d.lower() == district.lower()),
                     None)  # fmt: skip
        if found is None:
            raise SotError("IMD-404", f"no rain-gauge network for district {district}", 404)
        return found

    def crop_health(self, farmer_id: str) -> dict:
        record = self.world.land.get(farmer_id)
        if record is None:
            raise SotError("SAT-404", f"no mapped land for farmer {farmer_id}", 404)
        rain = self.world.rainfall.get(record.district)
        share = (rain or {}).get("percent_of_normal", 100) / 100
        jitter = int(hashlib.sha256(farmer_id.encode()).hexdigest()[:4], 16) / 0xFFFF
        ndvi = NORMAL_NDVI * min(1.05, 0.45 + 0.55 * share) * (0.92 + 0.12 * jitter)
        return {
            "farmer_id": farmer_id,
            "district": record.district,
            "village": record.village,
            "area_acres": round(sum(p.area_acres for p in record.parcels), 2),
            "ndvi": round(ndvi, 2),
            "normal_ndvi": NORMAL_NDVI,
            "percent_of_normal": round(ndvi / NORMAL_NDVI * 100),
            "observed_on": self.world.business_date.isoformat(),
            "source": "satellite pass (simulated)",
        }


def _hash(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)


class CropInsurance:
    """The crop insurance scheme's portal (PMFBY): is the farmer's crop insured?"""

    FARMER_SHARE = {"rabi": 1.5, "kharif": 2.0, "annual": 5.0}  # per cent of the sum insured
    SUM_INSURED_PER_ACRE = 24_000  # simulated: real sums insured follow the scale of finance

    def __init__(self, world: World) -> None:
        self.world = world

    def policy(self, farmer_id: str, season: str = "rabi") -> dict:
        record = self.world.land.get(farmer_id)
        if record is None:
            raise SotError("PMFBY-404", f"no farmer {farmer_id} on the insurance portal", 404)
        acres = round(sum(p.area_acres for p in record.parcels), 2)
        insured = self.SUM_INSURED_PER_ACRE * acres
        share = self.FARMER_SHARE.get(season, 1.5)
        enrolled = _hash(f"pmfby:{farmer_id}") % 3 != 0  # about two in three are insured
        return {
            "farmer_id": farmer_id,
            "scheme": "Pradhan Mantri Fasal Bima Yojana (simulated)",
            "season": season,
            "enrolled": enrolled,
            "policy_no": f"PMFBY-{_hash(farmer_id) % 10**8:08d}" if enrolled else None,
            "area_acres": acres,
            "sum_insured": insured,
            "farmer_premium_pct": share,
            "farmer_premium": round(insured * share / 100),
            "insurer": "Agriculture Insurance Company (simulated)" if enrolled else None,
        }


class AccountAggregator:
    """Bank statements from other banks, shared by the customer through an account aggregator.

    In India an account aggregator carries a customer's financial information from
    the banks that hold it (FIPs) to the bank asking (an FIU), under a consent the
    customer approves in the aggregator's app. Simulated: each PAN has the same
    accounts every time.
    """

    BANKS = ("State Bank of India", "Bank of Baroda", "a regional rural bank",
             "a district co-operative bank", "Punjab National Bank")  # fmt: skip

    def __init__(self, world: World) -> None:
        self.world = world

    def fetch(self, pan: str) -> dict:
        seed = _hash(f"aa:{pan}")
        count = seed % 3  # none, one or two accounts elsewhere
        accounts = []
        for i in range(count):
            h = _hash(f"aa:{pan}:{i}")
            months = 6 + h % 7
            accounts.append({
                "fip": self.BANKS[h % len(self.BANKS)],
                "account": f"XXXXXX{h % 10000:04d}",
                "type": "savings",
                "months_with_credits": months,
                "credits_12m": round(40_000 + (h % 30) * 9_000, -3),
                "average_balance": round(5_000 + (h % 20) * 1_500, -2),
                "bounced_payments_12m": 1 if h % 11 == 0 else 0,
            })  # fmt: skip
        return {
            "pan": pan,
            "consent_artefact": f"AA-{seed % 10**10:010d}",
            "as_of": self.world.business_date.isoformat(),
            "accounts": accounts,
            "credits_12m": sum(a["credits_12m"] for a in accounts),
        }
