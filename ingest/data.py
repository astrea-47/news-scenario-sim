"""Statistical time-series fetchers + correlation check.

Spec strings (provider:args):
  fred:FEDFUNDS                      FRED_API_KEY
  worldbank:USA/NY.GDP.MKTP.KD.ZG
  bls:CUUR0000SA0                    BLS_API_KEY (optional, raises limits)
  eia:PET.RWTC.D                     EIA_API_KEY (v2 seriesid route)
  sdmx:<full SDMX REST URL>          ECB / OECD / Eurostat / BIS / IMF (CSV)
  owid:<grapher-slug>/<Entity>
  who:<IndicatorCode>/<ISO3>
  nasdaq:<DB/DATASET>                NASDAQ_API_KEY
  csv:<path>/<column>                manual exports (Macrotrends, TE, IEA, ...)
Output: pandas Series indexed by period-start Timestamp, float values.
"""
from __future__ import annotations

import io
import math
import os
from datetime import date

import pandas as pd
from scipy import stats

from .http import Fetcher

_F: Fetcher | None = None


def _f() -> Fetcher:
    global _F
    if _F is None:
        _F = Fetcher(min_interval=0.5, timeout=60)
    return _F


def _key(name: str) -> str:
    v = os.environ.get(name, "")
    if not v:
        raise RuntimeError(f"{name} not set")
    return v


def to_period_start(s: str) -> pd.Timestamp:
    s = str(s).strip()
    if "-Q" in s or (len(s) == 6 and s[4] == "Q"):
        return pd.Period(s.replace("-", ""), freq="Q").start_time
    if len(s) == 7 and s[4] == "M":  # 2024M01 (IMF / WB monthly)
        s = s.replace("M", "-")
    if len(s) == 4:
        return pd.Timestamp(f"{s}-01-01")
    return pd.Timestamp(s).normalize()


def _series(dates, values, name: str) -> pd.Series:
    idx = [to_period_start(d) for d in dates]
    vals = pd.to_numeric(pd.Series(list(values)), errors="coerce").to_numpy()
    s = pd.Series(vals, index=pd.DatetimeIndex(idx), name=name).dropna()
    return s[~s.index.duplicated(keep="last")].sort_index()


def fred(series_id: str) -> pd.Series:
    r = _f().get("https://api.stlouisfed.org/fred/series/observations", check_robots=False,
                 params={"series_id": series_id, "api_key": _key("FRED_API_KEY"), "file_type": "json"})
    obs = r.json()["observations"]
    return _series([o["date"] for o in obs], [o["value"] for o in obs], f"fred:{series_id}")


def worldbank(arg: str) -> pd.Series:
    country, ind = arg.split("/", 1)
    r = _f().get(f"https://api.worldbank.org/v2/country/{country}/indicator/{ind}", check_robots=False,
                 params={"format": "json", "per_page": 20000})
    rows = r.json()[1] or []
    return _series([x["date"] for x in rows], [x["value"] for x in rows], f"worldbank:{arg}")


def bls(series_id: str) -> pd.Series:
    end = date.today().year
    payload = {"seriesid": [series_id], "startyear": str(end - 19), "endyear": str(end)}
    if os.environ.get("BLS_API_KEY"):
        payload["registrationkey"] = os.environ["BLS_API_KEY"]
    f = _f()
    r = f.s.post("https://api.bls.gov/publicAPI/v2/timeseries/data/", json=payload, timeout=f.timeout)
    r.raise_for_status()
    rows = r.json()["Results"]["series"][0]["data"]
    rows = [x for x in rows if x["period"].startswith(("M", "Q")) and x["period"] != "M13"]
    dates = [f"{x['year']}-{x['period'][1:]}" if x["period"][0] == "M" else f"{x['year']}Q{int(x['period'][1:])}" for x in rows]
    return _series(dates, [x["value"] for x in rows], f"bls:{series_id}")


def eia(series_id: str) -> pd.Series:
    r = _f().get(f"https://api.eia.gov/v2/seriesid/{series_id}", check_robots=False, params={"api_key": _key("EIA_API_KEY")})
    rows = r.json()["response"]["data"]
    return _series([x["period"] for x in rows], [x["value"] for x in rows], f"eia:{series_id}")


def sdmx(url: str) -> pd.Series:
    sep = "&" if "?" in url else "?"
    r = _f().get(url if "format=" in url else f"{url}{sep}format=csvdata", check_robots=False, headers={"Accept": "text/csv"})
    df = pd.read_csv(io.StringIO(r.text))
    tcol = next(c for c in df.columns if c.upper() in ("TIME_PERIOD", "TIME", "PERIOD"))
    vcol = next(c for c in df.columns if c.upper() in ("OBS_VALUE", "VALUE"))
    return _series(df[tcol], df[vcol], f"sdmx:{url[-40:]}")


def owid(arg: str) -> pd.Series:
    slug, entity = arg.split("/", 1)
    r = _f().get(f"https://ourworldindata.org/grapher/{slug}.csv", check_robots=False, params={"v": 1, "csvType": "full", "useColumnShortNames": "true"})
    df = pd.read_csv(io.StringIO(r.text))
    df = df[df["Entity"] == entity]
    vcol = [c for c in df.columns if c not in ("Entity", "Code", "Year", "Day")][0]
    tcol = "Day" if "Day" in df.columns else "Year"
    return _series(df[tcol].astype(str), df[vcol], f"owid:{arg}")


def who(arg: str) -> pd.Series:
    code, iso3 = arg.split("/", 1)
    r = _f().get(f"https://ghoapi.azureedge.net/api/{code}", check_robots=False,
                 params={"$filter": f"SpatialDim eq '{iso3}' and (Dim1 eq 'BTSX' or Dim1 eq 'SEX_BTSX' or Dim1 eq null)"})
    rows = r.json()["value"]
    return _series([str(x["TimeDim"]) for x in rows], [x["NumericValue"] for x in rows], f"who:{arg}")


def nasdaq(code: str) -> pd.Series:
    r = _f().get(f"https://data.nasdaq.com/api/v3/datasets/{code}.csv", check_robots=False, params={"api_key": _key("NASDAQ_API_KEY")})
    df = pd.read_csv(io.StringIO(r.text))
    return _series(df.iloc[:, 0], df.iloc[:, 1], f"nasdaq:{code}")


def csv_local(arg: str) -> pd.Series:
    path, col = arg.rsplit("/", 1)
    df = pd.read_csv(path)
    return _series(df.iloc[:, 0].astype(str), df[col], f"csv:{col}")


PROVIDERS = {"fred": fred, "worldbank": worldbank, "bls": bls, "eia": eia, "sdmx": sdmx,
             "owid": owid, "who": who, "nasdaq": nasdaq, "csv": csv_local}


def load(spec: str) -> pd.Series:
    prov, arg = spec.split(":", 1)
    if prov not in PROVIDERS:
        raise ValueError(f"unknown provider {prov!r}; known: {', '.join(PROVIDERS)}")
    return PROVIDERS[prov](arg)


_FREQ = {"D": "D", "W": "W", "M": "MS", "Q": "QS", "Y": "YS"}


def correlate(a: pd.Series, b: pd.Series, freq: str = "M", transform: str = "pct_change", lag: int = 0) -> dict:
    """Align on a common frequency, make stationary-ish, return Pearson + Spearman.

    lag > 0 shifts b forward: tests whether a(t) moves with b(t+lag).
    """
    a2 = a.resample(_FREQ[freq]).last()
    b2 = b.resample(_FREQ[freq]).last()
    df = pd.concat([a2.rename("a"), b2.rename("b")], axis=1, join="inner").dropna()
    if transform == "pct_change":
        df = df.pct_change(fill_method=None)
    elif transform == "diff":
        df = df.diff()
    elif transform != "level":
        raise ValueError("transform must be pct_change | diff | level")
    if lag:
        df["b"] = df["b"].shift(-lag)
    df = df.replace([math.inf, -math.inf], float("nan")).dropna()
    n = len(df)
    res: dict = {"a": a.name, "b": b.name, "freq": freq, "transform": transform, "lag": lag, "n": n,
                 "start": str(df.index.min().date()) if n else None, "end": str(df.index.max().date()) if n else None}
    if n < 3:
        res["warning"] = "overlap too short"
        return res
    pr = stats.pearsonr(df["a"], df["b"])
    sr = stats.spearmanr(df["a"], df["b"])
    res.update({"pearson_r": round(float(pr.statistic), 4), "pearson_p": float(pr.pvalue),
                "spearman_rho": round(float(sr.statistic), 4), "spearman_p": float(sr.pvalue)})
    warns = []
    if n < 24:
        warns.append(f"n={n} < 24: weak evidence")
    if transform == "level":
        warns.append("levels: spurious correlation risk (trends); prefer pct_change/diff")
    res["direction"] = "positive" if pr.statistic > 0 else "negative"
    res["note"] = "correlation, not causation"
    if warns:
        res["warning"] = "; ".join(warns)
    return res
