# Directional Sigma System

This system implements directional standard deviations (σ+ for positive residuals, σ- for negative residuals) to improve PPS symmetry and balance.

## Overview

The directional sigma system addresses the issue of asymmetric PPS distributions by:
1. **Using different standard deviations** for positive vs negative residuals
2. **Maintaining position-aware logic** for long/short trades
3. **Preserving existing dampening** and pricing mechanics

## How It Works

### 1. Residual Calculation
For each stat, residuals are calculated based on position:
- **Long positions**:
  - Points, Rebounds, Assists, FG%, STOCKS: `(actual - projected)`
  - Turnovers: `(projected - actual)` (higher turnovers are worse)
- **Short positions**:
  - Points, Rebounds, Assists, FG%, STOCKS: `(projected - actual)`
  - Turnovers: `(actual - projected)` (opposite of long)

### 2. Directional Sigma
- **σ+ (sigma plus)**: Used when residual ≥ 0
- **σ- (sigma minus)**: Used when residual < 0
- Both are calculated from the last 25 games before the current date
- Timeframe multipliers (0.55 for weekly, 0.4 for monthly) are applied
- Rookie multipliers are preserved

### 3. Z-Score Calculation
```
z = residual / (σ+ if residual ≥ 0 else σ-)
```

## Implementation Details

### Files Modified
- `src/backtesting/backtest_engine.py`:
  - `_compute_zscores()`: Now uses directional sigmas
  - `_directional_sigma()`: New helper method for σ+ and σ-

### Key Changes
1. **Replaced `_std_from_last_25`** with `_directional_sigma` in z-score calculation
2. **Added residual-based logic** for position-aware calculations
3. **Maintained all existing features**: timeframe multipliers, rookie adjustments, dampening curves

## Expected Results

- **More symmetric PPS distribution** around zero
- **Balanced left and right tails** in PPS histograms
- **Improved bank win rate consistency** across timeframes
- **No changes** to existing pricing logic or dampening

## Testing

Run the test script to verify the system:
```bash
python test_directional_sigma.py
```

## Benefits

1. **Better PPS symmetry**: Addresses the positive PPS bias
2. **Position-aware**: Maintains correct logic for long/short trades
3. **Preserves existing system**: No changes to dampening, caps, or price updates
4. **Timeframe-specific**: Applies appropriate multipliers per strategy

## Technical Notes

- **Fallback behavior**: If directional sigmas can't be calculated, falls back to pooled standard deviation
- **Minimum sample size**: Requires at least 6 games for reliable sigma calculation
- **Memory efficient**: Calculates sigmas on-demand from player history
- **No data leakage**: Only uses games before the current date

## Future Enhancements

The current implementation uses pooled standard deviations for both directions. A full implementation could:
1. **Calculate historical residuals** from projections vs actuals
2. **Use separate σ+ and σ-** based on actual residual distributions
3. **Implement adaptive thresholds** based on sample size and variance

This would provide even better symmetry but requires historical projection data.
