"""Data models for the sdamgia client."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ExamType(str, Enum):
    OGE = "oge"
    EGE = "ege"


class Subject(str, Enum):
    MATH = "math"
    MATHB = "mathb"  # EGE base math only
    PHYS = "phys"
    INF = "inf"
    RUS = "rus"
    BIO = "bio"
    EN = "en"
    CHEM = "chem"
    GEO = "geo"
    SOC = "soc"
    DE = "de"
    FR = "fr"
    LIT = "lit"
    SP = "sp"
    HIST = "hist"


@dataclass
class Image:
    url: str
    kind: str  # 'figure' (get_file: plans/diagrams/photos) | 'formula' (SVG) | 'other'


@dataclass
class Problem:
    id: str
    url: str
    topic: str = ""            # OGE/EGE task number, from "Тип N" or inherited
    scenario: str = ""         # first pbody text (shared scenario for applied tasks)
    condition: str = ""        # all condition pbodys, block/table-aware text
    condition_html: str = ""   # lossless source HTML of the condition
    answer: str = ""
    solution: str = ""         # text of the solution div (id="sol<N>")
    solution_html: str = ""    # lossless source HTML of the solution
    analogs: list[str] = field(default_factory=list)
    images: list[Image] = field(default_factory=list)             # condition images
    solution_images: list[Image] = field(default_factory=list)    # solution images


@dataclass
class Category:
    id: str
    name: str


@dataclass
class Topic:
    id: str
    name: str
    categories: list[Category] = field(default_factory=list)


@dataclass
class Catalog:
    topics: list[Topic] = field(default_factory=list)
    subject: Subject = Subject.MATH
    exam_type: ExamType = ExamType.OGE


@dataclass
class ProblemRef:
    id: str
    number: int
    url: str


@dataclass
class Variant:
    id: str
    url: str
    problems: list[ProblemRef] = field(default_factory=list)
    subject: Subject = Subject.MATH
    exam_type: ExamType = ExamType.OGE


@dataclass
class VariantInfo:
    id: str
    url: str
    title: str = ""
