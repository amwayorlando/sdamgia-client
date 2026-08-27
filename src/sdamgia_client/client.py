"""SdamgiaClient — discovery + self-validating content for all subjects."""

from __future__ import annotations

from .models import Catalog, ExamType, Problem, Subject, Variant, VariantInfo
from .parsers import (
    parse_catalog,
    parse_category_problems,
    parse_problem,
    parse_search_results,
    parse_variant,
    parse_variant_list,
    validate,
)
from .transport import SdamgiaError, SyncTransport

OGE_SUBJECTS = {
    Subject.MATH, Subject.PHYS, Subject.INF, Subject.RUS, Subject.BIO,
    Subject.EN, Subject.CHEM, Subject.GEO, Subject.SOC, Subject.DE,
    Subject.FR, Subject.LIT, Subject.SP, Subject.HIST,
}

EGE_SUBJECTS = {
    Subject.MATH, Subject.MATHB, Subject.PHYS, Subject.INF, Subject.RUS,
    Subject.BIO, Subject.EN, Subject.CHEM, Subject.GEO, Subject.SOC,
    Subject.DE, Subject.FR, Subject.LIT, Subject.SP, Subject.HIST,
}


class SdamgiaValidationError(SdamgiaError):
    """Problem page fetched fine but failed content validation."""

    def __init__(self, problem_id: str, issues: list[str]) -> None:
        self.problem_id = problem_id
        self.issues = issues
        super().__init__(f"problem {problem_id} failed validation: {'; '.join(issues)}")


class SdamgiaClient:
    """Client for sdamgia.ru (РешуОГЭ / РешуЕГЭ).

    Usage:
        from sdamgia_client import SdamgiaClient, Subject, ExamType

        client = SdamgiaClient(rps=2.5)
        p = client.get_problem("408182", Subject.MATH, ExamType.OGE)
        cat = client.get_catalog(Subject.MATH, ExamType.OGE)
        ids = client.get_category_problems("15", Subject.MATH, ExamType.OGE)
        vs = client.list_variants(Subject.MATH, ExamType.OGE)

    Thread-safety: the transport shares one rate budget and is safe to call
    from multiple threads, but the underlying httpx.Client is NOT — create one
    client per thread for parallel crawls (each with its own rps budget), or
    keep to a single thread.
    """

    def __init__(
        self,
        rps: float = 2.5,
        retries: int = 3,
        timeout: float = 25.0,
        user_agent: str | None = None,
        proxy: str | None = None,
    ) -> None:
        self._transport = SyncTransport(
            rps=rps, retries=retries, timeout=timeout,
            user_agent=user_agent or "",
            proxy=proxy,
        )

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def base_url(subject: Subject | str, exam_type: ExamType | str) -> str:
        return f"https://{Subject(subject).value}-{ExamType(exam_type).value}.sdamgia.ru"

    @staticmethod
    def _check(subject: Subject | str, exam_type: ExamType | str) -> None:
        subject = Subject(subject)
        exam_type = ExamType(exam_type)
        available = OGE_SUBJECTS if exam_type == ExamType.OGE else EGE_SUBJECTS
        if subject not in available:
            raise ValueError(f"subject {subject.value!r} not available for "
                             f"{exam_type.value.upper()}")

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> "SdamgiaClient":
        return self

    def __exit__(self, *args) -> None:
        self.close()

    # -- content ------------------------------------------------------------
    def get_problem(
        self,
        problem_id: str | int,
        subject: Subject | str = Subject.MATH,
        exam_type: ExamType | str = ExamType.OGE,
        topic_hint: str = "",
        validate_content: bool = True,
    ) -> Problem:
        """Fetch + parse one problem. Self-validating by default.

        topic_hint: tasks on older ФИПИ pages have no "Тип N" marker — pass
            the known task number and it is inherited.
        Raises SdamgiaValidationError on bad content (never returns garbage
        silently); SdamgiaError on transport failures."""
        self._check(subject, exam_type)
        base = self.base_url(subject, exam_type)
        url = f"{base}/problem"
        raw = self._transport.get(url, params={"id": str(problem_id)}).text
        p = parse_problem(raw, str(problem_id), base)
        if not p.topic and topic_hint:
            p.topic = str(topic_hint)
        if validate_content:
            issues = validate(p)
            if issues:
                raise SdamgiaValidationError(str(problem_id), issues)
        return p

    # -- discovery ----------------------------------------------------------
    def get_catalog(
        self,
        subject: Subject | str = Subject.MATH,
        exam_type: ExamType | str = ExamType.OGE,
    ) -> Catalog:
        self._check(subject, exam_type)
        base = self.base_url(subject, exam_type)
        raw = self._transport.get(f"{base}/prob_catalog").text
        return parse_catalog(raw, Subject(subject), ExamType(exam_type))

    def get_category_problems(
        self,
        category_id: str | int,
        subject: Subject | str = Subject.MATH,
        exam_type: ExamType | str = ExamType.OGE,
        page: int = 1,
    ) -> list[str]:
        self._check(subject, exam_type)
        base = self.base_url(subject, exam_type)
        raw = self._transport.get(
            f"{base}/test",
            params={"filter": "all", "theme": str(category_id), "page": str(page)},
        ).text
        return parse_category_problems(raw)

    def list_variants(
        self,
        subject: Subject | str = Subject.MATH,
        exam_type: ExamType | str = ExamType.OGE,
    ) -> list[VariantInfo]:
        """Real past-exam variants (the authoritative paper structure)."""
        self._check(subject, exam_type)
        base = self.base_url(subject, exam_type)
        raw = self._transport.get(f"{base}/newapi/general").text
        import json

        data = json.loads(raw)
        ids = data.get("ourVariants", [])
        return [VariantInfo(id=str(v), url=f"{base}/test?id={v}",
                            title=f"Вариант {i}")
                for i, v in enumerate(ids, start=1)]

    def get_variant(
        self,
        variant_id: str | int,
        subject: Subject | str = Subject.MATH,
        exam_type: ExamType | str = ExamType.OGE,
    ) -> Variant:
        self._check(subject, exam_type)
        base = self.base_url(subject, exam_type)
        raw = self._transport.get(f"{base}/test", params={"id": str(variant_id)}).text
        return parse_variant(raw, str(variant_id), base,
                             Subject(subject), ExamType(exam_type))

    def search(
        self,
        query: str,
        subject: Subject | str = Subject.MATH,
        exam_type: ExamType | str = ExamType.OGE,
        page: int = 1,
    ) -> list[str]:
        self._check(subject, exam_type)
        base = self.base_url(subject, exam_type)
        raw = self._transport.get(
            f"{base}/search", params={"search": query, "page": str(page)}
        ).text
        return parse_search_results(raw)
