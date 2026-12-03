# news-scenario-sim

Token-efficient news → script pipeline.

1. **ingest** (this stage, 0 LLM tokens): RSS → body extract → ≤3 facts + numbers → SimHash dedup → `out/news_YYYYMMDD.json` (~60 tokens/item).
2. **filter** (next): Haiku 5.5 scores relevance via Batch API.
3. **sim** (next): writer agents with strategy genomes compete; auditor scores; best survive.

## Item schema
```json
{"id":"3f2a9c1b0d4e","cat":"finance_markets","title":"…","facts":["…"],"nums":["5%","$82"],
 "src":"CNBC Finance","url":"…","ts":"2026-12-03T10:00:00+00:00","status":"full|summary|pdf","also":["Yahoo Finance"]}
```

## Commands
```bash
pip install -r requirements.txt
python -m ingest doctor                      # check all feeds
python -m ingest news [--cat tech_ai] [--no-body]
python -m ingest pdf                         # inbox/pdf/<id>.pdf -> out/pdf_*.json
python -m ingest queue-md                    # manual queue as markdown
python -m ingest corr fred:FEDFUNDS bls:CUUR0000SA0 --freq M --transform diff
```

## Manual queue
Blocked feeds (`SOURCE_DOWN`) and blocked/paywalled bodies (`BODY_MISSING`) go to
`out/manual_queue.json`. The `ingest` workflow mirrors it into one open GitHub
Issue labelled `manual-queue` (you get a notification on each update).
Supply text as `inbox/pdf/<id>.pdf` (local run) or attach the PDFs in a Claude chat.
`inbox/` and `out/` are git-ignored: full article text is never committed.

## Secrets (Settings → Secrets and variables → Actions)
`CONTACT_EMAIL` (SEC/BLS want a contact in the User-Agent), `FRED_API_KEY`,
`BLS_API_KEY`, `EIA_API_KEY`, `NASDAQ_API_KEY`; later `ANTHROPIC_API_KEY`.

## Rules
Polite fetching only: identifying User-Agent, robots.txt, ≥2 s per host.
No proxies, UA spoofing, CAPTCHA solving or headless logins into paid sites.
Paid content enters only via your own PDF exports or a licensed API.
