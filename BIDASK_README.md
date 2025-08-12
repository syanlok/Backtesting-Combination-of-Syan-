# Bid-Ask Threshold System

This system implements center + symmetric bid-ask adjustments per timeframe to balance bank win rates.

## Overview

The system learns from historical PPS data to:
1. **Center** PPS values by subtracting the median (mu)
2. **Apply symmetric hurdles** (±b) to achieve target bank win rates (~52-55%)

## Files

- `calibration/learn_bidask_from_pps.py` - Learns mu and b from historical data
- `pricing/bidask_threshold.py` - Applies adjustments at runtime
- `config/pps_bidask.json` - Configuration file with learned values
- `test_bidask.py` - Test script to verify functionality

## Usage

### 1. Calibration (One-time)

Learn mu and b from existing backtest outputs:

```bash
python -m calibration.learn_bidask_from_pps --edgeq 0.54 --out config/pps_bidask.json
```

- `--edgeq 0.54` targets ~54% bank win rate
- Adjust by ±0.01 if needed to get 52-55% range

### 2. Runtime

The system automatically applies adjustments in the backtest engine:

- **Long positions**: `pps_input = (pps - mu) - b`
- **Short positions**: `pps_input = (pps - mu) + b`
- **No standardization** - raw PPS units preserved

### 3. Testing

Verify the system works:

```bash
python test_bidask.py
```

## How It Works

1. **PPS Calculation**: Weighted sum of z-scores (unchanged)
2. **Bid-Ask Adjustment**: Center by mu, apply ±b hurdle
3. **Dampening**: Apply existing conservative/aggressive curves
4. **Price Update**: Calculate new price (unchanged)

## Expected Results

- **Balanced PPS distribution** around zero
- **Symmetric hurdles** for long/short positions
- **Target bank win rate** of 52-55% per timeframe
- **No changes** to existing pricing logic

## Troubleshooting

- **Missing config**: Run calibration script first
- **Wrong win rates**: Adjust `--edgeq` parameter
- **Import errors**: Check file paths and dependencies
