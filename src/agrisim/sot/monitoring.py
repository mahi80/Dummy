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
