#!/usr/bin/env python3
"""
Residual Diagnostics for Projections vs Actuals

Usage examples:
  python analyze_projection_residuals.py --timeframe intragame
  python analyze_projection_residuals.py --timeframe weekly --projections-root projections --stats-dir data/processed/stats --outdir results/residuals_analysis

What it does:
- Reads projections from: projections/<timeframe>/projections/*.csv
  (files named like "<player_name>_projections.csv")
- Reads actuals from: data/processed/stats/<player_name>_stats.csv
- Merges on ['date','player_name']; computes residuals:
    pts_resid       = points_actual - projected_points
    reb_resid       = rebounds_actual - projected_rebounds
    ast_resid       = assists_actual - projected_assists
    tov_resid       = projected_turnovers - turnovers_actual  # flipped so + is good performance
    stl_blk_resid   = (steals_actual + blocks_actual) - projected_steals_blocks
    fg_pct_resid    = fg_percentage_actual - projected_fg_percentage
- Produces:
    residuals_all.csv                        (row-level residuals)
    summary_overall.csv                      (mean/median/std/skew/kurt)
    summary_by_player.csv                    (mean residuals per player)
    calibration_by_proj_decile_<stat>.csv    (mean residual per decile of projected value)
    drift_by_month.csv                       (mean residuals by calendar month)
    rolling_mean_<stat>.csv                  (20-sample rolling mean over time)
    A few PNG plots (histograms + decile calibration curves)
"""

import os
import glob
import argparse
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from collections import OrderedDict
from typing import Union, Optional

# ---------- Config ----------
STATS = OrderedDict([
    ("points",        {"proj": "projected_points",        "act": "points_actual",        "resid_name": "pts_resid",     "flip": +1}),
    ("rebounds",      {"proj": "projected_rebounds",      "act": "rebounds_actual",      "resid_name": "reb_resid",     "flip": +1}),
    ("assists",       {"proj": "projected_assists",       "act": "assists_actual",       "resid_name": "ast_resid",     "flip": +1}),
    ("turnovers",     {"proj": "projected_turnovers",     "act": "turnovers_actual",     "resid_name": "tov_resid",     "flip": -1}),  # proj - actual
    ("steals_blocks", {"proj": "projected_steals_blocks", "act": None,                   "resid_name": "stl_blk_resid", "flip": +1}),
    ("fg_percentage", {"proj": "projected_fg_percentage", "act": "fg_percentage_actual", "resid_name": "fg_pct_resid",  "flip": +1}),
])

# actual file initially has: points, rebounds, assists, turnovers, steals, blocks, fg_percentage
ACTUAL_RENAME_MAP = {
    'points':        'points_actual',
    'rebounds':      'rebounds_actual',
    'assists':       'assists_actual',
    'turnovers':     'turnovers_actual',
    'steals':        'steals_actual',
    'blocks':        'blocks_actual',
    'fg_percentage': 'fg_percentage_actual'
}

def ensure_dir(p): os.makedirs(p, exist_ok=True)

def read_player_files(proj_fp: str, stats_dir: str) -> Optional[pd.DataFrame]:
    try:
        proj = pd.read_csv(proj_fp)
    except Exception as e:
        print(f"  ! Could not read projections: {proj_fp} ({e})")
        return None

    player_stub = os.path.basename(proj_fp).replace("_projections.csv", "")
    player_name = player_stub.replace("_", " ")

    stats_fp = os.path.join(stats_dir, f"{player_name}_stats.csv")
    if not os.path.exists(stats_fp):
        print(f"  ! Missing stats for {player_name} -> {stats_fp}")
        return None

    try:
        act = pd.read_csv(stats_fp)
    except Exception as e:
        print(f"  ! Could not read stats: {stats_fp} ({e})")
        return None

    # unify cols
    act = act.rename(columns=ACTUAL_RENAME_MAP)
    for col in ["date"]:  # parse dates
        if col in proj.columns: proj[col] = pd.to_datetime(proj[col])
        if col in act.columns:  act[col]  = pd.to_datetime(act[col])

    # For steals+blocks ACTUAL combined
    if 'steals_actual' in act.columns and 'blocks_actual' in act.columns:
        act['steals_blocks_actual'] = act['steals_actual'] + act['blocks_actual']

    # Force player_name column to match
    proj['player_name'] = proj.get('player_name', player_name)
    act['player_name']  = act.get('player_name',  player_name)

    merged = pd.merge(
        proj, act,
        on=['date', 'player_name'],
        how='inner',
        suffixes=('_proj', '_actual')
    )

    if merged.empty:
        print(f"  ! No matching rows after merge for {player_name}")
        return None

    return merged

def compute_residuals(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()

    # Build residuals per stat
    for stat, meta in STATS.items():
        proj_col = meta["proj"]
        resid_col = meta["resid_name"]
        flip = meta["flip"]

        if stat == "steals_blocks":
            act_col = "steals_blocks_actual"  # synthesized
        else:
            act_col = meta["act"]

        if proj_col not in out.columns or (act_col and act_col not in out.columns):
            # skip if missing
            continue

        if stat == "turnovers":
            # residual = projected - actual (so + means "fewer TO than projected" == good)
            out[resid_col] = out[proj_col] - out[act_col]
        else:
            out[resid_col] = out[act_col] - out[proj_col]

        # If flip == -1 we already did proj - act above; this keeps the sign convention uniform:
        # positive residual -> player exceeded projection (good performance)
        # (kept here for clarity; no extra multiply needed)
    return out

def describe(series: pd.Series) -> dict:
    s = series.dropna()
    if s.empty: return {"count": 0}
    return {
        "count": int(s.count()),
        "mean": float(s.mean()),
        "median": float(s.median()),
        "std": float(s.std(ddof=1)) if s.count() > 1 else 0.0,
        "skew": float(s.skew()) if s.count() > 2 else 0.0,
        "kurtosis": float(s.kurt()) if s.count() > 3 else 0.0,
        "p05": float(s.quantile(0.05)),
        "p25": float(s.quantile(0.25)),
        "p75": float(s.quantile(0.75)),
        "p95": float(s.quantile(0.95)),
    }

def calibration_by_decile(df: pd.DataFrame, proj_col: str, resid_col: str, bins=10) -> pd.DataFrame:
    ok = df[[proj_col, resid_col]].dropna()
    if ok.empty: return pd.DataFrame()
    ok = ok.copy()
    ok["decile"] = pd.qcut(ok[proj_col], q=bins, duplicates='drop')
    cal = ok.groupby("decile", observed=True)[[proj_col, resid_col]].agg(
        proj_avg=(proj_col, "mean"),
        resid_mean=(resid_col, "mean"),
        resid_median=(resid_col, "median"),
        resid_std=(resid_col, "std"),
        n=(resid_col, "count"),
    ).reset_index()
    return cal

def rolling_means(df: pd.DataFrame, resid_col: str, window=20) -> pd.DataFrame:
    x = df.sort_values("date")[["date", resid_col]].dropna().copy()
    if x.empty: return pd.DataFrame()
    x[f"rolling_mean_{window}"] = x[resid_col].rolling(window=window, min_periods=max(2, window//5)).mean()
    return x

def month_drift(df: pd.DataFrame) -> pd.DataFrame:
    x = df.copy()
    x["month"] = x["date"].dt.to_period("M").dt.to_timestamp()
    cols = [m["resid_name"] for m in STATS.values() if m["resid_name"] in x.columns]
    agg = {"n": ("player_name", "count")}
    for c in cols:
        agg[c] = (c, "mean")
    bym = x.groupby("month").agg(**agg).reset_index()
    return bym

def plot_hist(df: pd.DataFrame, resid_col: str, out_png: str, bins=60, xlim=None):
    s = df[resid_col].dropna()
    if s.empty: return
    plt.figure(figsize=(7,4))
    plt.hist(s, bins=bins)
    if xlim: plt.xlim(*xlim)
    plt.title(f"Histogram: {resid_col}")
    plt.xlabel("Residual"); plt.ylabel("Count")
    plt.tight_layout()
    plt.savefig(out_png, dpi=140); plt.close()

def plot_calibration(cal_df: pd.DataFrame, stat: str, out_png: str):
    if cal_df.empty: return
    plt.figure(figsize=(6,4))
    plt.plot(cal_df["proj_avg"], cal_df["resid_mean"], marker="o")
    plt.axhline(0, color="gray", linewidth=1)
    plt.title(f"Calibration (mean residual) vs projected: {stat}")
    plt.xlabel("Projected (bin mean)")
    plt.ylabel("Mean residual")
    plt.tight_layout()
    plt.savefig(out_png, dpi=140); plt.close()

def analyze(args):
    proj_dir = os.path.join(args.projections_root, args.timeframe, "projections")
    out_dir  = os.path.join(args.outdir, args.timeframe)
    ensure_dir(out_dir)

    files = sorted(glob.glob(os.path.join(proj_dir, "*_projections.csv")))
    if not files:
        print(f"No projection files in {proj_dir}")
        return

    all_rows = []
    print(f"Scanning {len(files)} projection files under {proj_dir} ...")
    for fp in files:
        merged = read_player_files(fp, args.stats_dir)
        if merged is None or merged.empty: continue
        merged = compute_residuals(merged)
        all_rows.append(merged)

    if not all_rows:
        print("No data merged; exiting.")
        return

    df = pd.concat(all_rows, ignore_index=True)
    # keep only columns we need for analysis output
    keep = ["date","player_name","opponent","team"] if "team" in df.columns else ["date","player_name","opponent"]
    for stat in STATS.values():
        keep.append(stat["proj"])
    for stat in STATS.values():
        rn = stat["resid_name"]
        if rn in df.columns: keep.append(rn)

    df_out = df[[c for c in keep if c in df.columns]].copy()
    df_out.to_csv(os.path.join(out_dir, "residuals_all.csv"), index=False)
    print(f"Saved row-level residuals -> {out_dir}/residuals_all.csv")

    # ----- overall summary
    overall_rows = []
    for stat, meta in STATS.items():
        resid_col = meta["resid_name"]
        if resid_col in df_out.columns:
            d = describe(df_out[resid_col]); d["stat"] = stat
            overall_rows.append(d)
    overall = pd.DataFrame(overall_rows)[["stat","count","mean","median","std","skew","kurtosis","p05","p25","p75","p95"]]
    overall.to_csv(os.path.join(out_dir, "summary_overall.csv"), index=False)
    print(f"Saved overall summary -> summary_overall.csv")

    # ----- by-player bias table
    byp = []
    group = df_out.groupby("player_name", observed=True)
    for pname, g in group:
        row = {"player_name": pname, "n": len(g)}
        for stat, meta in STATS.items():
            rc = meta["resid_name"]
            if rc in g.columns:
                row[f"{rc}_mean"] = g[rc].mean()
        byp.append(row)
    byp_df = pd.DataFrame(byp).sort_values("n", ascending=False)
    byp_df.to_csv(os.path.join(out_dir, "summary_by_player.csv"), index=False)
    print(f"Saved by-player biases -> summary_by_player.csv")

    # ----- month/season drift
    month_df = month_drift(df_out)
    month_df.to_csv(os.path.join(out_dir, "drift_by_month.csv"), index=False)
    print(f"Saved drift by month -> drift_by_month.csv")

    # ----- calibration per stat (residual vs projected deciles)
    for stat, meta in STATS.items():
        proj_col  = meta["proj"]
        resid_col = meta["resid_name"]
        if proj_col not in df_out.columns or resid_col not in df_out.columns: continue
        cal = calibration_by_decile(df_out, proj_col, resid_col, bins=10)
        cal_fp = os.path.join(out_dir, f"calibration_by_proj_decile_{stat}.csv")
        cal.to_csv(cal_fp, index=False)
        plot_calibration(cal, stat, os.path.join(out_dir, f"calibration_curve_{stat}.png"))
        print(f"Saved calibration for {stat} -> {os.path.basename(cal_fp)}")

    # ----- rolling mean (temporal bias)
    for stat, meta in STATS.items():
        resid_col = meta["resid_name"]
        if resid_col not in df_out.columns: continue
        roll = rolling_means(df_out, resid_col, window=args.rolling_window)
        if roll.empty: continue
        roll.to_csv(os.path.join(out_dir, f"rolling_mean_{stat}.csv"), index=False)

    # ----- quick histograms
    for stat, meta in STATS.items():
        resid_col = meta["resid_name"]
        if resid_col not in df_out.columns: continue
        plot_hist(df_out, resid_col, os.path.join(out_dir, f"hist_{stat}.png"))

    print(f"Residual analysis complete -> {out_dir}")

def parse_args():
    p = argparse.ArgumentParser(description="Residual diagnostics for projections vs actuals.")
    p.add_argument("--timeframe", choices=["intragame","weekly","monthly"], required=True)
    p.add_argument("--projections-root", default="projections", help="Root folder containing <timeframe>/projections/")
    p.add_argument("--stats-dir", default="data/processed/stats", help="Folder with '<player>_stats.csv'")
    p.add_argument("--outdir", default="results/residuals_analysis", help="Where to write CSVs/plots")
    p.add_argument("--rolling-window", type=int, default=20, help="Window for rolling mean files")
    return p.parse_args()

if __name__ == "__main__":
    analyze(parse_args())
