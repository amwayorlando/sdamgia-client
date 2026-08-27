# sdamgia-client

Self-validating Python client for [sdamgia.ru](https://sdamgia.ru)
(РешуОГЭ / РешуЕГЭ) — the Russian exam-preparation platform. Discovery plus a
**correct, self-validating content parser** for all subjects and both exams.

[Русский](README.md) · MIT License

## Why this exists

Scraping sdamgia.ru for real exam content is harder than it looks. The
slippery parts:

- Applied tasks (e.g. math tasks 1-5) have TWO condition blocks: a shared
  scenario plus the per-task question. A naive parser reads the second block
  as the *solution* — the question ends up in the wrong field and the real
  solution is lost.
- No validation in typical approaches — corrupted parses are returned
  silently.
- Tables, malformed nested `<p>` markup, and relative figure URLs are all
  easy to mangle.

This client fixes the parser, validates every parse, and ships a frozen
self-test so a future sdamgia HTML change breaks loudly instead of silently
corrupting a question bank.

## Install

```bash
pip install sdamgia-client
```

## Usage

```python
from sdamgia_client import SdamgiaClient, Subject, ExamType

client = SdamgiaClient(rps=2.5)

# Content — correct + validated
p = client.get_problem("408182", Subject.MATH, ExamType.OGE)
p.condition, p.scenario, p.answer, p.solution
p.images            # figures/formulas with kind
p.solution_images   # explainer images (formula steps, geometry figures)

# Discovery
cat = client.get_catalog(Subject.MATH, ExamType.OGE)       # topics 1:1 to exam tasks
ids = client.get_category_problems("15", Subject.MATH, ExamType.OGE)
vs  = client.list_variants(Subject.MATH, ExamType.OGE)     # real past-exam variants
var = client.get_variant(vs[0].id, Subject.MATH, ExamType.OGE)
```

All subjects work (`Subject.RUS`, `Subject.PHYS`, ...) for both `ExamType.OGE`
and `ExamType.EGE` — the base URL is built from the enums.

## Validation

`get_problem()` validates every parse and raises `SdamgiaValidationError`
on bad content (condition empty / suspiciously long, answer missing for
Part 1, non-numeric topic, relative image URLs, figures present in HTML but
not captured). Problems are never returned corrupted silently.

Topics on older ФИПИ pages have no `Тип N` marker; pass `topic_hint` to
inherit the task number:

```python
p = client.get_problem("137272", Subject.MATH, ExamType.OGE, topic_hint="2")
```

## Self-test

```bash
sdamgia-selftest
# or
python -m sdamgia_client.selftest
```

Fetches a frozen set of known-good problems and asserts the invariants
(including that a scenario family shares byte-identical scenario text and
that tables render as rows). Run before any big crawl.

## Politeness

- Rate-limited (default 2.5 rps), retries with backoff, 429 honors
  `Retry-After`, a dead gateway fails fast instead of hanging forever.
- The rate limiter is thread-safe; create one client per thread for parallel
  crawls (httpx.Client is not thread-safe).

## Notes

- Content is scraped from the public site (robots.txt unrestricted). The
  discovery parsers are adapted from the MIT-licensed `oge-sdamgia-api`
  (princeofscale fork); the content parser and validation are original.

## License

MIT
