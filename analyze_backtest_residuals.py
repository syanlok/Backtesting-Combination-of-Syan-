#!/usr/bin/env python3
"""
Simplified Residual Analysis for Backtest Engine Output

This script analyzes residuals from your backtest engine results to identify projection biases.
Since your backtest engine generates projections internally, we'll work with the output data.

Usage:
  python analyze_backtest_residuals.py --timeframe weekly --strategy aggressive
"""

import os
import argparse
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from collections import OrderedDict

# ---------- Config ----------
STATS = OrderedDict([
    ("points",        {"proj": "projected_points",        "act": "points",        "resid_name": "pts_resid"}),
    ("rebounds",      {"proj": "projected_rebounds",      "act": "rebounds",      "resid_name": "reb_resid"}),
    ("assists",       {"proj": "projected_assists",       "act": "assists",       "resid_name": "ast_resid"}),
    ("turnovers",     {"proj": "projected_turnovers",     "act": "turnovers",     "resid_name": "tov_resid"}),
    ("steals_blocks", {"proj": "projected_steals_blocks", "act": "steals_blocks_actual", "resid_name": "stl_blk_resid"}),
    ("fg_percentage", {"proj": "projected_fg_percentage", "act": "fg_percentage", "resid_name": "fg_pct_resid"}),
])

def ensure_dir(p): 
    os.makedirs(p, exist_ok=True)

def create_sample_projections_from_stats(stats_file: str, output_dir: str):
    """
    Create sample projection files from your actual stats for testing.
    This simulates what projections would look like with some systematic bias.
    """
    print(f"Creating sample projections from {stats_file}...")
    
    # Read actual stats
    df = pd.read_csv(stats_file)
    df['date'] = pd.to_datetime(df['date'])
    
    # Group by player
    players = df['player_name'].unique()
    
    for player in players:
        player_data = df[df['player_name'] == player].copy()
        
        # Create "projections" with systematic bias for testing
        projections = player_data.copy()
        
        # Add systematic bias to simulate real projection errors
        # Points: underestimate by 2.5 on average
        projections['projected_points'] = player_data['points'] - 2.5 + np.random.normal(0, 1.5, len(player_data))
        
        # Rebounds: slight overestimate
        projections['projected_rebounds'] = player_data['rebounds'] + 0.3 + np.random.normal(0, 0.8, len(player_data))
        
        # Assists: underestimate by 1.0
        projections['projected_assists'] = player_data['assists'] - 1.0 + np.random.normal(0, 1.0, len(player_data))
        
        # Turnovers: slight overestimate (projecting more TO than actual)
        projections['projected_turnovers'] = player_data['turnovers'] + 0.2 + np.random.normal(0, 0.5, len(player_data))
        
        # Steals + Blocks: underestimate
        projections['projected_steals_blocks'] = (player_data['steals'] + player_data['blocks']) - 0.5 + np.random.normal(0, 0.6, len(player_data))
        
        # FG%: slight overestimate
        projections['projected_fg_percentage'] = player_data['fg_percentage'] + 0.02 + np.random.normal(0, 0.05, len(player_data))
        
        # Ensure projections are reasonable
        projections['projected_points'] = np.maximum(projections['projected_points'], 0)
        projections['projected_rebounds'] = np.maximum(projections['projected_rebounds'], 0)
        projections['projected_assists'] = np.maximum(projections['projected_assists'], 0)
        projections['projected_turnovers'] = np.maximum(projections['projected_turnovers'], 0)
        projections['projected_steals_blocks'] = np.maximum(projections['projected_steals_blocks'], 0)
        projections['projected_fg_percentage'] = np.clip(projections['projected_fg_percentage'], 0, 1)
        
        # Save projection file
        player_stub = player.replace(" ", "_")
        proj_file = os.path.join(output_dir, f"{player_stub}_projections.csv")
        
        # Keep only necessary columns
        keep_cols = ['date', 'player_name', 'opponent'] + [f'projected_{col}' for col in ['points', 'rebounds', 'assists', 'turnovers', 'steals_blocks', 'fg_percentage']]
        projections[keep_cols].to_csv(proj_file, index=False)
        
    print(f"Created sample projections for {len(players)} players in {output_dir}")

def read_player_files(proj_fp: str, stats_file: str):
    """Read and merge projection and stats files."""
    try:
        proj = pd.read_csv(proj_fp)
    except Exception as e:
        print(f"  ! Could not read projections: {proj_fp} ({e})")
        return None

    player_stub = os.path.basename(proj_fp).replace("_projections.csv", "")
    player_name = player_stub.replace("_", " ")

    try:
        # Read the consolidated stats file
        act = pd.read_csv(stats_file)
        # Filter for this specific player
        act = act[act['player_name'] == player_name].copy()
        if act.empty:
            print(f"  ! Player {player_name} not found in stats file")
            return None
    except Exception as e:
        print(f"  ! Could not read stats: {stats_file} ({e})")
        return None

    # Parse dates
    for col in ["date"]:
        if col in proj.columns: proj[col] = pd.to_datetime(proj[col])
        if col in act.columns:  act[col]  = pd.to_datetime(act[col])

    # For steals+blocks ACTUAL combined
    if 'steals' in act.columns and 'blocks' in act.columns:
        act['steals_blocks_actual'] = act['steals'] + act['blocks']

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

def compute_residuals(df):
    """Compute residuals for each stat."""
    out = df.copy()

    for stat, meta in STATS.items():
        proj_col = meta["proj"]
        resid_col = meta["resid_name"]

        if stat == "steals_blocks":
            act_col = "steals_blocks_actual"
        else:
            act_col = meta["act"]

        if proj_col not in out.columns or (act_col and act_col not in out.columns):
            continue

        if stat == "turnovers":
            # residual = projected - actual (so + means "fewer TO than projected" == good)
            out[resid_col] = out[proj_col] - out[act_col]
        else:
            out[resid_col] = out[act_col] - out[proj_col]

    return out

def describe(series):
    """Calculate descriptive statistics."""
    s = series.dropna()
    if s.empty: 
        return {"count": 0}
    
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

def analyze_residuals(args):
    """Main analysis function."""
    
    # Create sample projections if they don't exist
    proj_dir = os.path.join(args.projections_root, args.timeframe, "projections")
    ensure_dir(proj_dir)
    
    # Check if we have projection files, if not create sample ones
    proj_files = glob.glob(os.path.join(proj_dir, "*_projections.csv"))
    if not proj_files:
        print("No projection files found. Creating sample projections for testing...")
        create_sample_projections_from_stats(args.stats_file, proj_dir)
        proj_files = glob.glob(os.path.join(proj_dir, "*_projections.csv"))
    
    if not proj_files:
        print("Still no projection files. Exiting.")
        return

    # Create output directory
    out_dir = os.path.join(args.outdir, args.timeframe)
    ensure_dir(out_dir)

    print(f"Analyzing {len(proj_files)} projection files...")
    
    all_rows = []
    for fp in proj_files:
        merged = read_player_files(fp, args.stats_file)
        if merged is None or merged.empty: 
            continue
        merged = compute_residuals(merged)
        all_rows.append(merged)

    if not all_rows:
        print("No data merged. Exiting.")
        return

    df = pd.concat(all_rows, ignore_index=True)
    
    # Save all residuals
    df.to_csv(os.path.join(out_dir, "residuals_all.csv"), index=False)
    print(f"Saved residuals -> {out_dir}/residuals_all.csv")

    # Overall summary
    overall_rows = []
    for stat, meta in STATS.items():
        resid_col = meta["resid_name"]
        if resid_col in df.columns:
            d = describe(df[resid_col])
            d["stat"] = stat
            overall_rows.append(d)
    
    if overall_rows:
        overall = pd.DataFrame(overall_rows)
        overall.to_csv(os.path.join(out_dir, "summary_overall.csv"), index=False)
        print(f"Saved overall summary -> {out_dir}/summary_overall.csv")
        
        # Print key findings
        print("\n=== RESIDUAL ANALYSIS RESULTS ===")
        for _, row in overall.iterrows():
            stat = row['stat']
            mean = row['mean']
            if abs(mean) > 0.5:  # Significant bias threshold
                direction = "UNDERESTIMATED" if mean > 0 else "OVERESTIMATED"
                print(f"{stat:12}: {mean:6.2f} ({direction})")
            else:
                print(f"{stat:12}: {mean:6.2f} (GOOD)")

    # By-player summary
    byp = []
    group = df.groupby("player_name")
    for pname, g in group:
        row = {"player_name": pname, "n": len(g)}
        for stat, meta in STATS.items():
            rc = meta["resid_name"]
            if rc in g.columns:
                row[f"{rc}_mean"] = g[rc].mean()
        byp.append(row)
    
    if byp:
        byp_df = pd.DataFrame(byp).sort_values("n", ascending=False)
        byp_df.to_csv(os.path.join(out_dir, "summary_by_player.csv"), index=False)
        print(f"Saved player summary -> {out_dir}/summary_by_player.csv")

    print(f"\nAnalysis complete! Check {out_dir} for detailed results.")

def parse_args():
    p = argparse.ArgumentParser(description="Residual analysis for backtest engine output.")
    p.add_argument("--timeframe", choices=["intragame","weekly","monthly"], required=True)
    p.add_argument("--strategy", choices=["aggressive","conservative"], default="aggressive")
    p.add_argument("--projections-root", default="projections", help="Root folder for projections")
    p.add_argument("--stats-file", default="data/all_stats.csv", help="Stats file to use")
    p.add_argument("--outdir", default="results/residuals_analysis", help="Output directory")
    return p.parse_args()

if __name__ == "__main__":
    import glob
    analyze_residuals(parse_args())
