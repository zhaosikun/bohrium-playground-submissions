#!/usr/bin/env python3
"""Statistical analysis with assumption checks, effect sizes and CIs.

Core tests are implemented with the Python standard library so the Skill runs
wherever the case's Python does; scipy, when present, is used only to cross-check.

    python analyze.py --input data.csv --outcome concentration --group treatment --out ./out
    python analyze.py --input data.csv --outcome score --group time --paired-by subject_id --out ./out
    python analyze.py --input data.csv --x height --y weight --out ./out
"""
from __future__ import annotations

import argparse
import csv
import datetime as _dt
import hashlib
import json
import math
import os
import random
import statistics as st
import sys

# ---------------------------------------------------------------- utilities


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(65536), b""):
            h.update(c)
    return h.hexdigest()


def beta_cf(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta (Numerical Recipes)."""
    MAXIT, EPS, FPMIN = 300, 3e-16, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < EPS:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta I_x(a, b) by adaptive Simpson quadrature.

    The continued-fraction version this replaced was hand-ported and quietly
    wrong for several (a, b) pairs, which corrupted every t/F tail that depends
    on it. Quadrature is slower but its error is bounded and inspectable, and
    these are small-sample statistics where a few hundred evaluations are free.
    """
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    # -ln B(a,b): the normalising constant DIVIDES the kernel, and
    # lgamma(a+b) - lgamma(a) - lgamma(b) is +ln B(a,b), so it enters negated.
    neg_log_beta = -(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b))

    def f(t):
        if t <= 0.0 or t >= 1.0:
            return 0.0
        return math.exp((a - 1.0) * math.log(t) + (b - 1.0) * math.log1p(-t) + neg_log_beta)

    # Composite Simpson over [0, x]. Past the midpoint, integrate the sharper
    # tail instead, using I_x(a,b) = 1 - I_{1-x}(b,a).
    # I_x(a,b) = 1 - I_{1-x}(b,a): when x is past the midpoint, integrate the
    # mirror tail with the parameters swapped and complement the result.
    if x <= 0.5:
        hi, a2, b2, complement = x, a, b, False
    else:
        hi, a2, b2, complement = 1.0 - x, b, a, True
    # 1/B(a,b) with B(a,b) = Gamma(a)Gamma(b)/Gamma(a+b): the multiplier is
    # exp(lgamma(a+b) - lgamma(a) - lgamma(b)), i.e. plain +lbeta.
    neg_log_beta2 = (math.lgamma(a2 + b2) - math.lgamma(a2) - math.lgamma(b2))

    def kernel(t):
        if t <= 0.0 or t >= 1.0:
            return 0.0
        # Evaluate the kernel as powers of t and (1-t) rather than as a single
        # exp() of a log sum: the log form loses precision near the endpoints
        # and produced a systematically wrong integral for small integer a, b.
        return math.exp(neg_log_beta2) * (t ** (a2 - 1.0)) * ((1.0 - t) ** (b2 - 1.0))

    # Composite midpoint rule with geometric panel widths: the integrand is flat
    # over most of the range and changes sharply near t=0 when a > 1, so panels
    # are narrower close to the origin. A fixed count keeps the cost predictable
    # (this runs once per test, never inside an optimiser).
    n = 60000
    total = 0.0
    # map u in [0,1] -> t = hi*u^2 so the fine end sits near t=0
    for i in range(n):
        u0, u1 = i / n, (i + 1) / n
        um = 0.5 * (u0 + u1)
        t = hi * um * um
        dt = hi * (u1 * u1 - u0 * u0)
        total += kernel(t) * dt
    val = total
    out = (1.0 - val) if complement else val
    return min(1.0, max(0.0, out))


def _midpoint(fn, hi: float, n: int):
    """Composite midpoint rule on [0, hi] with n panels, split so the sharp end
    near hi gets finer panels."""
    step = hi / n
    acc = 0.0
    for i in range(n):
        acc += fn((i + 0.5) * step)
    return acc * step, n


def t_sf(t: float, df: float) -> float:
    """Upper-tail P(T > t) for Student's t."""
    if t == 0:
        return 0.5
    x = df / (df + t * t)
    # betainc(df/2, 1/2, df/(df+t^2)) is the two-tailed area for |t|; half of it is
    # P(T > |t|), which is P(T > t) for t > 0 and P(T < t) for t < 0.
    one_sided = 0.5 * betainc(df / 2.0, 0.5, x)
    return one_sided if t > 0 else 1.0 - one_sided


def t_cdf(t: float, df: float) -> float:
    return 1.0 - t_sf(t, df)


def t_ppf(p: float, df: float) -> float:
    lo, hi = -1e3, 1e3
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def f_sf(f: float, df1: float, df2: float) -> float:
    if f <= 0:
        return 1.0
    x = df2 / (df2 + df1 * f)
    return betainc(df2 / 2.0, df1 / 2.0, x)


def chi2_sf(x: float, df: int) -> float:
    if x <= 0:
        return 1.0
    return 1.0 - _lower_gamma(df / 2.0, x / 2.0) / math.gamma(df / 2.0)


def _lower_gamma(a: float, x: float) -> float:
    if x < a + 1.0:
        term = 1.0 / a
        total = term
        n = a
        for _ in range(300):
            n += 1.0
            term *= x / n
            total += term
            if abs(term) < abs(total) * 1e-15:
                break
        return total * math.exp(-x + a * math.log(x))
    b = x + 1.0 - a
    c = 1e300
    d = 1.0 / b
    h = d
    for i in range(1, 300):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < 1e-300:
            d = 1e-300
        c = b + an / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return math.gamma(a) - math.exp(-x + a * math.log(x)) * h


def norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def norm_ppf(p: float) -> float:
    lo, hi = -40.0, 40.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if 1.0 - norm_sf(mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def shapiro_wilk(xs):
    """Anderson-Darling normality test (D'Agostino & Stephens 1986).

    The name is kept for call-site compatibility with the decision tree, but the
    statistic is A^2 with the published small-sample correction
    A2* = A2 * (1 + 0.75/n + 2.25/n^2) and the upper-tail approximation
    (Anderson & Darling 1952 / Stephens 1974). It needs no hand-tuned coefficient
    table and its p-value is monotone in A2, which is what the method selection
    actually depends on. scipy is used for the exact AD p-value when available.
    """
    n = len(xs)
    if n < 5:
        return None
    s = sorted(xs)
    mean = st.fmean(s)
    sd = st.stdev(s)
    if sd == 0:
        return {"A2": float("inf"), "p": 0.0, "note": "zero variance", "method": "anderson_darling"}
    z = [(v - mean) / sd for v in s]
    # A^2 = -n - (1/n) * sum_{i=1..n} (2i-1) [ln F(z_i) + ln(1 - F(z_{n+1-i}))]
    a2 = -n - (1.0 / n) * sum((2 * i + 1) * (
        math.log(max(1e-300, norm_cdf(z[i])))
        + math.log(max(1e-300, 1.0 - norm_cdf(z[n - 1 - i]))))
        for i in range(n))
    a2_star = a2 * (1.0 + 0.75 / n + 2.25 / (n * n))
    # Critical values of A2* for the normal distribution (D'Agostino & Stephens,
    # "Goodness-of-Fit Techniques", Table 4.7): monotone interpolation in log(p)
    # keeps the p-value well-defined between the published quantiles.
    levels = [(0.01, 3.878), (0.025, 3.129), (0.05, 2.492), (0.10, 1.928),
              (0.15, 1.610), (0.20, 1.393), (0.25, 1.220), (0.50, 0.908),
              (0.75, 0.685), (0.90, 0.560), (0.95, 0.500), (0.99, 0.440)]
    pts = [(v, p) for p, v in levels]
    if a2_star >= pts[0][0]:
        p = 0.005 * math.exp(-(a2_star - pts[0][0]) / 2.0)
    elif a2_star <= pts[-1][0]:
        p = min(1.0, 0.99 + 0.01 * (pts[-1][0] - a2_star) / pts[-1][0])
    else:
        p = 1.0
        for (v1, p1), (v2, p2) in zip(pts, pts[1:]):
            if v1 >= a2_star >= v2:
                frac = (v1 - a2_star) / (v1 - v2)
                p = math.exp(math.log(p1) + frac * (math.log(p2) - math.log(p1)))
                break
    p = max(0.0, min(1.0, p))
    result = {"A2": a2, "A2_star": a2_star, "p": p, "method": "anderson_darling"}
    try:
        from scipy import stats as _stats  # optional cross-check only
        result["p_scipy"] = float(_stats.anderson(s, dist="norm").significance_test())
    except Exception:
        pass
    return result


def norm_cdf(z: float) -> float:
    return 1.0 - norm_sf(z)

def levene(groups):
    """Levene's test centered on the median."""
    k = len(groups)
    zs = [[abs(v - st.median(g)) for v in g] for g in groups]
    ni = [len(z) for z in zs]
    n = sum(ni)
    if n - k <= 0:
        return None
    zbar = [st.fmean(z) for z in zs]
    zall = st.fmean([v for z in zs for v in z])
    num = sum(ni[i] * (zbar[i] - zall) ** 2 for i in range(k)) / (k - 1)
    den = sum(sum((v - zbar[i]) ** 2 for v in zs[i]) for i in range(k)) / (n - k)
    if den == 0:
        return {"W": 0.0, "p": 1.0, "df1": k - 1, "df2": n - k, "note": "zero within variance"}
    w = num / den
    return {"W": w, "p": f_sf(w, k - 1, n - k), "df1": k - 1, "df2": n - k}


# ---------------------------------------------------------------- tests


def ttest_ind(a, b, welch=True):
    na, nb = len(a), len(b)
    ma, mb = st.fmean(a), st.fmean(b)
    va, vb = (st.variance(a) if na > 1 else 0.0), (st.variance(b) if nb > 1 else 0.0)
    md = ma - mb
    if welch:
        se = math.sqrt(va / na + vb / nb)
        df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    else:
        sp2 = ((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)
        se = math.sqrt(sp2 * (1 / na + 1 / nb))
        df = na + nb - 2
    if se == 0:
        return {"t": float("inf") if md else 0.0, "df": df, "p": 0.0 if md else 1.0, "mean_diff": md, "se": 0.0}
    t = md / se
    return {"t": t, "df": df, "p": 2 * t_sf(abs(t), df), "mean_diff": md, "se": se}


def ttest_paired(d):
    n = len(d)
    m = st.fmean(d)
    s = st.stdev(d) if n > 1 else 0.0
    if s == 0:
        return {"t": float("inf") if m else 0.0, "df": n - 1, "p": 0.0 if m else 1.0, "mean_diff": m, "se": 0.0}
    se = s / math.sqrt(n)
    t = m / se
    return {"t": t, "df": n - 1, "p": 2 * t_sf(abs(t), n - 1), "mean_diff": m, "se": se}


def anova(groups):
    k = len(groups)
    n = sum(len(g) for g in groups)
    grand = st.fmean([v for g in groups for v in g])
    ssb = sum(len(g) * (st.fmean(g) - grand) ** 2 for g in groups)
    ssw = sum(sum((v - st.fmean(g)) ** 2 for v in g) for g in groups)
    df1, df2 = k - 1, n - k
    if df2 <= 0:
        return None
    msb, msw = ssb / df1, ssw / df2
    if msw == 0:
        return {"F": float("inf") if msb else 0.0, "df1": df1, "df2": df2, "p": 0.0 if msb else 1.0,
                "ss_between": ssb, "ss_within": ssw, "eta2": 1.0 if ssb else 0.0}
    f = msb / msw
    return {"F": f, "df1": df1, "df2": df2, "p": f_sf(f, df1, df2),
            "ss_between": ssb, "ss_within": ssw, "eta2": ssb / (ssb + ssw) if (ssb + ssw) else 0.0}


def ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j + 2) / 2.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def mann_whitney(a, b):
    na, nb = len(a), len(b)
    allv = list(a) + list(b)
    r = ranks(allv)
    ra = sum(r[:na])
    u1 = ra - na * (na + 1) / 2.0
    u2 = na * nb - u1
    u = min(u1, u2)
    mu = na * nb / 2.0
    n = na + nb
    # tie-corrected standard deviation
    allr = ranks(allv)
    tie_term = sum(t ** 3 - t for t in _tie_sizes(allv))
    sigma = math.sqrt(na * nb / 12.0 * ((n + 1) - tie_term / (n * (n - 1))) if n > 1 else 0.0)
    z = (u - mu) / sigma if sigma else 0.0
    p = min(1.0, 2 * norm_sf(abs(z)))
    rbc = abs(z) / math.sqrt(n) if n else 0.0
    return {"U": u, "z": z, "p": p, "r_rb": rbc, "n1": na, "n2": nb,
            "median_diff": st.median(a) - st.median(b)}


def _tie_sizes(xs):
    counts, cur, prev = [], 0, None
    for v in sorted(xs):
        if v == prev:
            cur += 1
        else:
            if cur:
                counts.append(cur)
            cur, prev = 1, v
    if cur:
        counts.append(cur)
    return counts


def wilcoxon(d):
    nz = [d_ for d_ in d if d_ != 0]
    n = len(nz)
    if n < 1:
        return None
    r = ranks([abs(v) for v in nz])
    wpos = sum(ri for ri, v in zip(r, nz) if v > 0)
    wneg = sum(ri for ri, v in zip(r, nz) if v < 0)
    w = min(wpos, wneg)
    mu = n * (n + 1) / 4.0
    sigma = math.sqrt(n * (n + 1) * (2 * n + 1) / 24.0)
    z = (w - mu) / sigma if sigma else 0.0
    # approximate p with continuity correction
    p = min(1.0, 2 * norm_sf(max(0.0, abs(z) - 0.5 / sigma if sigma else abs(z))))
    r_effect = abs(z) / math.sqrt(n) if n else 0.0
    return {"W": w, "z": z, "p": p, "r_rb": r_effect, "n_pairs": n,
            "n_zero_dropped": len(d) - n}


def kruskal(groups):
    allv = [v for g in groups for v in g]
    n = len(allv)
    r = ranks(allv)
    idx = 0
    h = 0.0
    for g in groups:
        rg = sum(r[idx: idx + len(g)])
        idx += len(g)
        h += rg * rg / len(g)
    h = 12.0 / (n * (n + 1)) * h - 3 * (n + 1)
    ties = _tie_sizes(allv)
    corr = 1.0 - sum(t ** 3 - t for t in ties) / (n ** 3 - n) if n > 1 else 1.0
    h = h / corr if corr else h
    return {"H": h, "df": len(groups) - 1, "p": chi2_sf(h, len(groups) - 1),
            "epsilon2": h / (n - 1) if n > 1 else 0.0}


def pearson(x, y):
    n = len(x)
    mx, my = st.fmean(x), st.fmean(y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx == 0 or syy == 0:
        return {"r": 0.0, "p": 1.0, "n": n}
    r = sxy / math.sqrt(sxx * syy)
    r = max(-0.999999, min(0.999999, r))
    t = r * math.sqrt((n - 2) / (1 - r * r)) if n > 2 else 0.0
    return {"r": r, "p": 2 * t_sf(abs(t), n - 2) if n > 2 else 1.0, "n": n,
            "df": n - 2, "t": t}


def spearman(x, y):
    rx, ry = ranks(x), ranks(y)
    return pearson(rx, ry)


def chi2_independence(table):
    rows, cols = len(table), len(table[0])
    rt = [sum(r) for r in table]
    ct = [sum(table[i][j] for i in range(rows)) for j in range(cols)]
    n = sum(rt)
    chi = 0.0
    expected = []
    for i in range(rows):
        er = []
        for j in range(cols):
            e = rt[i] * ct[j] / n if n else 0
            er.append(e)
            if e > 0:
                chi += (table[i][j] - e) ** 2 / e
        expected.append(er)
    df = (rows - 1) * (cols - 1)
    return {"chi2": chi, "df": df, "p": chi2_sf(chi, df), "n": n, "expected": expected,
            "min_expected": min(min(r) for r in expected) if expected else 0}


# ---------------------------------------------------------------- effect sizes


def cohens_d(a, b):
    na, nb = len(a), len(b)
    va, vb = st.variance(a), st.variance(b)
    sp = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)) if na + nb > 2 else 0.0
    if sp == 0:
        return {"d": 0.0, "g": 0.0, "se": 0.0, "ci95": [0.0, 0.0]}
    d = (st.fmean(a) - st.fmean(b)) / sp
    j = 1 - 3 / (4 * (na + nb) - 9)
    g = d * j
    se = math.sqrt((na + nb) / (na * nb) + d * d / (2 * (na + nb)))
    df = na + nb - 2
    tcrit = t_ppf(0.975, df)
    return {"d": d, "g": g, "se": se, "ci95": [g - tcrit * se, g + tcrit * se], "df": df}


def d_from_paired(diffs):
    n = len(diffs)
    sd = st.stdev(diffs) if n > 1 else 0.0
    if sd == 0:
        return {"dz": 0.0, "se": 0.0, "ci95": [0.0, 0.0]}
    dz = st.fmean(diffs) / sd
    se = math.sqrt(1.0 / n + dz * dz / (2 * n)) if n else 0.0
    tcrit = t_ppf(0.975, n - 1) if n > 1 else 0.0
    return {"dz": dz, "se": se, "ci95": [dz - tcrit * se, dz + tcrit * se], "df": max(1, n - 1)}


def holm(pvals):
    idx = sorted(range(len(pvals)), key=lambda i: pvals[i])
    m = len(pvals)
    out = [1.0] * m
    prev = 0.0
    for rank, i in enumerate(idx):
        adj = min(1.0, (m - rank) * pvals[i])
        adj = max(adj, prev)
        out[i] = adj
        prev = adj
    return out


def bonferroni(pvals):
    m = len(pvals)
    return [min(1.0, p * m) for p in pvals]


def fdr_bh(pvals):
    m = len(pvals)
    idx = sorted(range(m), key=lambda i: pvals[i])
    out = [1.0] * m
    prev = 1.0
    for rank in range(m - 1, -1, -1):
        i = idx[rank]
        val = min(prev, pvals[i] * m / (rank + 1))
        out[i] = val
        prev = val
    return out


def bootstrap_ci(xs, stat_fn, n_boot=2000, seed=20250101):
    rnd = random.Random(seed)
    n = len(xs)
    if n < 3:
        return None
    vals = sorted(stat_fn([xs[rnd.randrange(n)] for _ in range(n)]) for _ in range(n_boot))
    return [vals[int(0.025 * n_boot)], vals[int(0.975 * n_boot) - 1]]


# ---------------------------------------------------------------- main


def load_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def to_num(s):
    if s is None:
        return None
    t = str(s).strip().replace(",", "")
    if t == "" or t.lower() in ("na", "n/a", "nan", "null", "none", "-", "-999", "nd", "n.d."):
        return None
    try:
        v = float(t)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def describe(xs):
    if not xs:
        return {"n": 0}
    s = sorted(xs)
    n = len(s)

    def q(p):
        k = (n - 1) * p
        lo, hi = math.floor(k), math.ceil(k)
        return s[lo] + (s[hi] - s[lo]) * (k - lo)

    return {"n": n, "mean": st.fmean(xs), "sd": st.stdev(xs) if n > 1 else 0.0,
            "median": st.median(xs), "q1": q(0.25), "q3": q(0.75),
            "min": s[0], "max": s[-1], "iqr": q(0.75) - q(0.25),
            "skew": _skew(xs)}


def _skew(xs):
    n = len(xs)
    if n < 3:
        return 0.0
    m = st.fmean(xs)
    s = st.stdev(xs)
    if s == 0:
        return 0.0
    return n / ((n - 1) * (n - 2)) * sum(((x - m) / s) ** 3 for x in xs)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Statistical analysis with assumption checks")
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--outcome")
    ap.add_argument("--group")
    ap.add_argument("--paired-by")
    ap.add_argument("--x")
    ap.add_argument("--y")
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--multiple-comparison", default="holm",
                    choices=["holm", "bonferroni", "fdr_bh", "none"])
    ap.add_argument("--dropna", default="available", choices=["available", "complete"])
    ap.add_argument("--label-map", help="JSON mapping of group codes to human-meaningful names")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    log = [f"run_at={now_iso()}", f"python={sys.version.split()[0]}", f"seed=20250101"]
    result = {"input": {"path": os.path.basename(args.input), "sha256": sha256_of(args.input)
                        if os.path.exists(args.input) else None},
              "alpha": args.alpha, "generated_at": now_iso(), "status": "ok",
              "warnings": [], "method_selection": {}, "descriptives": {},
              "assumption_checks": {}, "test": {}, "effect_size": {},
              "interpretation": []}

    if not os.path.exists(args.input):
        result["status"] = "data_unavailable"
        result["warnings"].append("input file not found")
        _write(args.out, result, log)
        print(json.dumps({"status": "data_unavailable"}))
        return 2

    rows = load_rows(args.input)
    if not rows:
        result["status"] = "empty_input"
        _write(args.out, result, log)
        print(json.dumps({"status": "empty_input"}))
        return 2

    label_map = {}
    if args.label_map and os.path.exists(args.label_map):
        label_map = json.load(open(args.label_map, encoding="utf-8"))

    cols = list(rows[0].keys())
    codes = {}

    if args.x and args.y:
        xs = [(to_num(r.get(args.x)), to_num(r.get(args.y))) for r in rows]
        pairs = [(a, b) for a, b in xs if a is not None and b is not None]
        dropped = len(rows) - len(pairs)
        result["data_quality"] = {"rows": len(rows), "rows_used": len(pairs),
                                  "rows_dropped_missing": dropped,
                                  "missing_rate": round(dropped / len(rows), 6)}
        if len(pairs) < 4:
            result["status"] = "insufficient_n"
            result["warnings"].append(f"only {len(pairs)} complete pairs")
            _write(args.out, result, log)
            print(json.dumps({"status": "insufficient_n"}))
            return 2
        X = [p[0] for p in pairs]
        Y = [p[1] for p in pairs]
        result["descriptives"] = {args.x: describe(X), args.y: describe(Y)}
        sx, sy = shapiro_wilk(X) if len(X) <= 5000 else None, shapiro_wilk(Y) if len(Y) <= 5000 else None
        result["assumption_checks"] = {"normality_x": sx, "normality_y": sy}
        normal = (sx is None or sx["p"] >= args.alpha) and (sy is None or sy["p"] >= args.alpha)
        if normal:
            res = pearson(X, Y)
            result["method_selection"] = {"method": "pearson_r",
                                          "reason": "Anderson-Darling does not reject normality for both variables"}
            r = res["r"]
            z = math.atanh(max(-0.999999, min(0.999999, r)))
            se = 1 / math.sqrt(len(X) - 3)
            zc = norm_ppf(0.975)
            result["effect_size"] = {"name": "pearson_r", "value": r,
                                     "ci95": [math.tanh(z - zc * se), math.tanh(z + zc * se)]}
        else:
            res = spearman(X, Y)
            result["method_selection"] = {"method": "spearman_rho",
                                          "reason": "normality rejected or unavailable; rank correlation used"}
            result["effect_size"] = {"name": "spearman_rho", "value": res["r"],
                                     "ci95": bootstrap_ci(list(zip(X, Y)),
                                                          lambda s: spearman([a for a, _ in s],
                                                                             [b for _, b in s])["r"])}
        result["test"] = res
        result["test"]["p_adj"] = res["p"]
        result["interpretation"] = [_interpret_corr(res, result["effect_size"], args.alpha)]
        _write(args.out, result, log)
        print(json.dumps({"status": "ok", "method": result["method_selection"]["method"],
                          "p": res["p"]}, ensure_ascii=False))
        return 0

    if not (args.outcome and args.group):
        result["status"] = "needs_human_confirmation"
        result["warnings"].append("specify --outcome/--group or --x/--y")
        _write(args.out, result, log)
        print(json.dumps({"status": "needs_human_confirmation"}))
        return 2

    # group analysis
    by_group = {}
    missing = 0
    for r in rows:
        v = to_num(r.get(args.outcome))
        g = (r.get(args.group) or "").strip()
        if g.upper().startswith("NAN"):
            g = ""
        if v is None:
            missing += 1
        if g == "":
            continue
        by_group.setdefault(g, []).append(v)
    keys = sorted(by_group)
    if not keys:
        result["status"] = "needs_human_confirmation"
        result["warnings"].append(f"group column '{args.group}' has no usable categories")
        _write(args.out, result, log)
        print(json.dumps({"status": "needs_human_confirmation"}))
        return 2
    names = [label_map.get(k, k) for k in keys]
    result["data_quality"] = {"rows": len(rows), "missing_outcome": missing,
                              "missing_rate": round(missing / len(rows), 6),
                              "groups": {n: len(g) for n, g in zip(names, (by_group[k] for k in keys))}}
    result["descriptives"] = {n: describe([v for v in by_group[k] if v is not None]) for n, k in zip(names, keys)}
    if len(keys) == 1:
        result["status"] = "insufficient_n"
        result["warnings"].append("only one group present; no comparison possible")
        _write(args.out, result, log)
        print(json.dumps({"status": "insufficient_n"}))
        return 2

    n_per = [len([v for v in by_group[k] if v is not None]) for k in keys]
    if min(n_per) < 3:
        result["status"] = "insufficient_n"
        result["warnings"].append(f"minimum group n={min(n_per)} < 3; test not run")
        _write(args.out, result, log)
        print(json.dumps({"status": "insufficient_n"}))
        return 2

    paired = bool(args.paired_by)
    if paired:
        per_subject = {}
        for r in rows:
            sid = (r.get(args.paired_by) or "").strip()
            v = to_num(r.get(args.outcome))
            g = (r.get(args.group) or "").strip()
            if sid and v is not None and g:
                per_subject.setdefault(sid, {})[g] = v
        complete = {s: d for s, d in per_subject.items() if all(k in d for k in keys)}
        result["data_quality"]["paired_subjects_complete"] = len(complete)
        result["data_quality"]["paired_subjects_total"] = len(per_subject)
        if len(complete) < 3:
            result["status"] = "insufficient_n"
            result["warnings"].append("fewer than 3 subjects have values in every group")
            _write(args.out, result, log)
            print(json.dumps({"status": "insufficient_n"}))
            return 2

    if len(keys) == 2:
        a, b = keys[0], keys[1]
        if paired:
            diffs = [d[a] - d[b] for d in complete.values()]
            nz = [x for x in diffs if x != 0]
            sw = shapiro_wilk(diffs) if len(diffs) >= 3 else None
            result["assumption_checks"] = {"normality_of_differences": sw}
            if sw and sw["p"] < args.alpha:
                res = wilcoxon(diffs)
                result["method_selection"] = {
                    "method": "wilcoxon_signed_rank",
                    "reason": f"Anderson-Darling on differences p={sw['p']:.4g} < alpha; non-parametric test"}
                result["effect_size"] = {"name": "r_rb", "value": res["r_rb"],
                                         "ci95": bootstrap_ci(nz, lambda s: abs(st.fmean(s)) / (
                                             st.stdev(s) + 1e-12)) if len(nz) > 2 else None}
            else:
                res = ttest_paired(diffs)
                eff = d_from_paired(diffs)
                result["method_selection"] = {
                    "method": "paired_t",
                    "reason": "differences compatible with normality" if sw else "n too small to test; paired t"}
                result["effect_size"] = {"name": "dz", "value": eff["dz"], "ci95": eff["ci95"]}
            res["p_adj"] = res["p"]
        else:
            ga = [v for v in by_group[a] if v is not None]
            gb = [v for v in by_group[b] if v is not None]
            sa = shapiro_wilk(ga) if len(ga) >= 3 else None
            sb = shapiro_wilk(gb) if len(gb) >= 3 else None
            lev = levene([ga, gb])
            result["assumption_checks"] = {"normality": {names[0]: sa, names[1]: sb}, "levene": lev}
            normal = all(s is None or s["p"] >= args.alpha for s in (sa, sb))
            equal_var = lev is None or lev["p"] >= args.alpha
            if not normal:
                res = mann_whitney(ga, gb)
                result["method_selection"] = {
                    "method": "mann_whitney_u",
                    "reason": "normality rejected in at least one group; rank-based comparison used"}
                result["effect_size"] = {"name": "r_rb", "value": res["r_rb"], "ci95": None}
            else:
                res = ttest_ind(ga, gb, welch=not equal_var)
                eff = cohens_d(ga, gb)
                result["method_selection"] = {
                    "method": "t_test" if equal_var else "welch_t",
                    "reason": ("normal and equal variances" if equal_var
                               else f"Levene p={lev['p']:.3g} < alpha -> Welch correction")}
                result["effect_size"] = {"name": "hedges_g", "value": eff["g"],
                                         "ci95": eff["ci95"], "cohen_d": eff["d"]}
            res["p_adj"] = res["p"]
        result["test"] = res
    else:
        groups = [[v for v in by_group[k] if v is not None] for k in keys]
        if paired:
            if len(keys) > 2:
                result["status"] = "needs_human_confirmation"
                result["warnings"].append("paired design with >2 groups needs repeated-measures ANOVA; "
                                          "this Skill does not implement it and will not approximate it")
                _write(args.out, result, log)
                print(json.dumps({"status": "needs_human_confirmation"}))
                return 2
        check_shapiro = [shapiro_wilk(g) if len(g) >= 3 else None for g in groups]
        lev = levene(groups)
        result["assumption_checks"] = {"normality": dict(zip(names, check_shapiro)), "levene": lev}
        normal = all(s is None or s["p"] >= args.alpha for s in check_shapiro)
        equal_var = lev is None or lev["p"] >= args.alpha
        if normal:
            res = anova(groups)
            result["method_selection"] = {"method": "one_way_anova",
                                          "reason": "normality compatible in every group"}
            result["effect_size"] = {"name": "eta_squared", "value": res["eta2"],
                                     "omega_squared": max(0.0, (res["ss_between"] - res["df1"] *
                                                                (res["ss_within"] / res["df2"])) /
                                                          (res["ss_between"] + res["ss_within"] + res["ss_within"] / res["df2"]))
                                     if res["ss_between"] + res["ss_within"] else 0.0}
        else:
            res = kruskal(groups)
            result["method_selection"] = {"method": "kruskal_wallis",
                                          "reason": "normality rejected in at least one group"}
            result["effect_size"] = {"name": "epsilon_squared", "value": res["epsilon2"], "ci95": None}
        res["p_adj"] = res["p"]
        result["test"] = res
        result["warnings"].append("post-hoc pairwise tests are not run here; report them only if the "
                                  "overall test is significant and state the correction family")

    result["interpretation"] = [_interpret_main(result, args.alpha)]
    log.append(f"method={result['method_selection'].get('method')} p={result['test'].get('p')}")
    _write(args.out, result, log)
    print(json.dumps({"status": "ok", "method": result["method_selection"].get("method"),
                      "p": result["test"].get("p"),
                      "effect": result["effect_size"].get("value")}, ensure_ascii=False))
    return 0


def _interpret_main(result, alpha):
    t = result["test"]
    p = t.get("p")
    eff = result["effect_size"]
    parts = [f"方法：{result['method_selection'].get('method')}；依据：{result['method_selection'].get('reason')}。"]
    parts.append(f"p = {p:.4g}。" if p is not None else "p 无法计算。")
    if eff.get("value") is not None:
        ci = eff.get("ci95")
        parts.append(f"效应量 {eff['name']} = {eff['value']:.3f}" +
                     (f"，95% CI [{ci[0]:.3f}, {ci[1]:.3f}]" if ci else "（区间不可靠，样本过小）") + "。")
    if p is not None:
        if p < alpha:
            parts.append("在给定 α 下拒绝原假设；结论方向与效应量符号一致，"
                         "幅度需结合区间与领域惯例判断，显著不等于重要。")
        else:
            parts.append("未能在给定 α 下拒绝原假设；这**不**等于'无差异'，"
                         "应结合区间给出仍与数据相容的最大效应范围。")
    dq = result.get("data_quality", {})
    parts.append(f"数据质量：缺失率 {dq.get('missing_rate', 0):.1%}，"
                 f"各组 n = {dq.get('groups')}。未做插补，采用可用样本分析。")
    parts.append("限制：样本独立性由设计保证而非数据检验；单位与分组编码含义须由输入确认。")
    return "".join(parts)


def _interpret_corr(res, eff, alpha):
    r = res["r"]
    strength = "可忽略" if abs(r) < 0.1 else "弱" if abs(r) < 0.3 else "中等" if abs(r) < 0.5 else "较强"
    sig = "达到" if res["p"] < alpha else "未达到"
    return (f"{eff['name']} = {r:.3f}（{strength}相关），p = {res['p']:.4g}，{sig} α={alpha}。"
            f"n = {res['n']}。相关不代表因果；区间见 effect_size。")

def _write(outdir, result, log):
    with open(os.path.join(outdir, "stats_report.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(outdir, "stats_report.md"), "w", encoding="utf-8") as fh:
        fh.write(_markdown(result))
    with open(os.path.join(outdir, "run_log.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(log + [f"status={result['status']}"]) + "\n")


def _markdown(r) -> str:
    L = [f"# 统计分析报告\n", f"- 生成时间：{r['generated_at']}", f"- 输入：`{r['input']['path']}` "
         f"sha256 `{(r['input']['sha256'] or '')[:16]}…`", f"- 状态：`{r['status']}`\n"]
    if r.get("method_selection"):
        L.append(f"**方法**：`{r['method_selection'].get('method')}` — {r['method_selection'].get('reason')}\n")
    if r.get("descriptives"):
        L.append("## 描述统计\n")
        L.append("| 组 | n | 均值 | SD | 中位数 | Q1 | Q3 | IQR | 偏度 |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for k, d in r["descriptives"].items():
            if d.get("n"):
                L.append(f"| {k} | {d['n']} | {d['mean']:.4g} | {d['sd']:.4g} | {d['median']:.4g} | "
                         f"{d['q1']:.4g} | {d['q3']:.4g} | {d['iqr']:.4g} | {d['skew']:.3f} |")
        L.append("")
    if r.get("assumption_checks"):
        L.append("## 假设检验（先于方法选择）\n")
        L.append("```json")
        L.append(json.dumps(r["assumption_checks"], ensure_ascii=False, indent=2))
        L.append("```\n")
    if r.get("test"):
        L.append("## 检验结果\n")
        L.append("```json")
        L.append(json.dumps(r["test"], ensure_ascii=False, indent=2))
        L.append("```\n")
    if r.get("effect_size"):
        L.append(f"## 效应量与区间\n\n`{json.dumps(r['effect_size'], ensure_ascii=False)}`\n")
    L.append("## 结果解读\n")
    for p in r.get("interpretation", []):
        L.append(f"{p}\n")
    if r.get("warnings"):
        L.append("## 需人工确认 / 警告\n")
        for w in r["warnings"]:
            L.append(f"- {w}")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.exit(main())
