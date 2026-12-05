"""Mocked systems of truth. Each one is a plain class over the synthetic world.

They know nothing about HTTP: the simulated service bus exposes them as services.
"""

from agrisim.sot.business_registry import BusinessRegistry
from agrisim.sot.core_banking import CoreBanking
from agrisim.sot.credit_bureau import CreditBureau
from agrisim.sot.errors import SotError
from agrisim.sot.kyc_registry import KycRegistry
from agrisim.sot.land_records import LandRecords
from agrisim.sot.loan_system import LoanSystem
from agrisim.sot.monitoring import AccountAggregator, CropInsurance, Monitoring

__all__ = [
    "AccountAggregator",
    "CropInsurance",
    "BusinessRegistry",
    "CoreBanking",
    "CreditBureau",
    "KycRegistry",
    "LandRecords",
    "LoanSystem",
    "Monitoring",
    "SotError",
]
