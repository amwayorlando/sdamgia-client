"""sdamgia-client — self-validating client for sdamgia.ru (РешуОГЭ/РешуЕГЭ).

Discovery (catalog, category problem lists, real variants) plus a FIXED,
self-validating content parser — unlike `oge-sdamgia-api`, get_problem()
returns correct content for applied tasks and never silently returns
corrupted problems.

Run the frozen self-test before any big crawl:
    sdamgia-selftest            # or: python -m sdamgia_client.selftest
"""

from .client import SdamgiaClient, SdamgiaValidationError
from .models import Catalog, Category, ExamType, Image, Problem, ProblemRef, Subject, Topic, Variant, VariantInfo
from .transport import RateLimiter, SdamgiaError, SyncTransport

__all__ = [
    "SdamgiaClient",
    "SdamgiaValidationError",
    "SdamgiaError",
    "RateLimiter",
    "SyncTransport",
    "Subject",
    "ExamType",
    "Problem",
    "Image",
    "Catalog",
    "Topic",
    "Category",
    "Variant",
    "VariantInfo",
    "ProblemRef",
]

__version__ = "0.1.0"
