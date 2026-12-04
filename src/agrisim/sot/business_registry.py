"""The GST network and the Udyam (MSME) registry, as one simulated system each."""

from __future__ import annotations

from agrisim.sot.errors import SotError
from agrisim.world.model import World


class BusinessRegistry:
    def __init__(self, world: World) -> None:
        self.world = world

    def gst_profile(self, pan: str) -> dict:
        """The GST registration on a PAN and its last twelve monthly returns (GSTR-3B)."""
        business = self.world.businesses.get(pan)
        if business is None or business.gstin is None:
            raise SotError("BIZ-404", "no GST registration on this PAN", 404)
        filings = [
            {"period": f.period, "turnover": f.turnover, "filed_on_time": f.filed_on_time}
            for f in business.filings
        ]
        filed = len(filings)
        return {
            "gstin": business.gstin,
            "legal_name": business.legal_name,
            "trade_name": business.trade_name,
            "status": business.gst_status,
            "registered_on": business.started_on,
            "filings": filings,
            "turnover_12m": round(sum(f["turnover"] for f in filings), 2),
            "on_time_share": round(sum(f["filed_on_time"] for f in filings) / filed, 2)
            if filed
            else None,
        }

    def udyam(self, pan: str) -> dict:
        business = self.world.businesses.get(pan)
        if business is None or business.udyam_no is None:
            raise SotError("BIZ-404", "no Udyam registration on this PAN", 404)
        return {
            "udyam_no": business.udyam_no,
            "enterprise_name": business.trade_name,
            "owner": business.legal_name,
            "category": business.udyam_category,
            "activity": business.activity,
            "started_on": business.started_on,
        }
