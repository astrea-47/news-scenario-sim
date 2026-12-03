# CLAUDE.md — news-scenario-sim

## Chat
- Replies to the user: Azerbaijani, terse (`az-terse`). Code, commands, errors: English.

## Pipeline contract
- Downstream stages read ONLY `out/news_*.json` / `out/pdf_*.json` (schema in README). Never web-search for news inside a script-writing task.
- Category keys: `finance_markets`, `macro_data`, `neuro_psych`, `tech_ai`.
- Finance content: facts, scenarios, correlations only. No buy/sell calls. No "not financial advice" lines in VO/captions; keep the AI-generated disclosure.
- Correlations: report n, period, transform, Pearson + Spearman with p; say "correlation, not causation".

## Red lines
- No ToS evasion: no proxies, UA spoofing, CAPTCHA solving, headless logins into paid sites.
- Paid text only via the user's own PDF exports or licensed APIs; never commit article text.
- Public sources only; no personal addresses or live location.
- No third-party skill/plugin/MCP server without a `repo-audit` verdict and the user's explicit yes.

## Dev
- `python -m pytest -q` must pass before every commit.
- Minimal deps (requirements.txt). Optional libs (trafilatura) must stay optional.
