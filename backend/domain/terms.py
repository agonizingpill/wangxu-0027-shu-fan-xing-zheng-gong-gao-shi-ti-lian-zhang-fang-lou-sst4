"""Vocabulary used by the simulated records office approval chain."""
from enum import StrEnum
from typing import Annotated

from pydantic import StringConstraints


Reference = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9-]{3,40}$")]


class Topic(StrEnum):
    PREMISES = "premises"
    PEDESTRIAN = "pedestrian"
    EXPIRY = "expiry"
    ACCESS = "access"
    EXHIBIT = "exhibit"
    FUNDING = "funding"


class Chapter(StrEnum):
    REGISTRY = "registry"
    OPERATIONS = "operations"
    ACCESSIBILITY = "accessibility"
    ARCHIVE = "archive"
    FINANCE = "finance"
