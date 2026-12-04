"""Land records, the crop-sown registry and the scale of finance."""

from __future__ import annotations

from dataclasses import asdict

from agrisim.sot.errors import SotError
from agrisim.world.model import World


class LandRecords:
    def __init__(self, world: World) -> None:
        self.world = world

    def land(self, farmer_id: str) -> dict:
        if farmer_id in self.world.land_outages:
            raise SotError("AGRI-503", "state land-records portal is unavailable", 503)
        record = self.world.land.get(farmer_id)
        if record is None:
            raise SotError("AGRI-404", f"no land record for farmer {farmer_id}", 404)
        data = asdict(record)
        data["total_area_acres"] = round(sum(p.area_acres for p in record.parcels), 2)
        return data

    def crops(self, farmer_id: str, season: str) -> dict:
        records = [asdict(c) for c in self.world.crops.get(farmer_id, []) if c.season == season]
        return {"farmer_id": farmer_id, "season": season, "records": records}

    def scale_of_finance(self, state: str, district: str, crop: str) -> dict:
        value = self.world.scale_of_finance.get((state, district, crop))
        if value is None:
            raise SotError("AGRI-404", f"no scale of finance for {crop} in {district}", 404)
        return {"state": state, "district": district, "crop": crop, "rupees_per_acre": value}
