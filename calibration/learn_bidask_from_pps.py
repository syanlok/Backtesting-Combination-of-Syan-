# calibration/learn_bidask_from_pps.py
import argparse, json, os, glob
import numpy as np
import pandas as pd

TF_DIRS = {
    "intragame": "price_changes/intragame",
    "weekly":    "price_changes/weekly",
    "monthly":   "price_changes/monthly",
}

def _read_pps_from_dir(path):
    files = glob.glob(os.path.join(path, "all_*_price_changes.csv"))
    if not files:
        files = glob.glob(os.path.join(path, "*.csv"))
    parts = []
    for f in files:
        try:
            df = pd.read_csv(f, usecols=lambda c: c.lower() in ("pps","risk_level","strategy"))
            parts.append(df)
        except Exception:
            pass
    if not parts:
        return pd.Series(dtype=float)
    df = pd.concat(parts, ignore_index=True)
    col = "pps" if "pps" in df.columns else (next((c for c in df.columns if c.lower()=="pps"), None))
    if col is None:
        return pd.Series(dtype=float)
    return pd.to_numeric(df[col], errors="coerce").dropna()

def learn_center_and_hurdle(pps: pd.Series, edge_q: float):
    """Return (mu, b) in PPS units. No standardization."""
    if pps.empty:
        return 0.0, 0.0
    mu = float(pps.median())
    centered = pps - mu
    # pick the bank-win quantile as the hurdle (e.g., 0.54 ⇒ ~54% bank WR)
    b = float(np.quantile(centered, edge_q))
    return mu, b

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--edgeq", type=float, default=0.54, help="target bank win-rate quantile (e.g., 0.54)")
    ap.add_argument("--out", type=str, default="config/pps_bidask.json")
    args = ap.parse_args()

    out = {}
    for tf, path in TF_DIRS.items():
        pps = _read_pps_from_dir(path)
        mu, b = learn_center_and_hurdle(pps, args.edgeq)
        out[tf] = {"mu": mu, "b": b}

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(out, f, indent=2)
    print(f"[bidask] wrote {args.out}: {out}")

if __name__ == "__main__":
    main()
