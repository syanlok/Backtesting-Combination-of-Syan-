# Residual Analysis Guide

This guide explains how to interpret the residual analysis results and fix projection biases.

## What to Look At First

### 1. `summary_overall.csv` - Overall Bias Check
**Look for:**
- **Mean residuals > 0**: Projections are too low (players beat them consistently)
- **Mean residuals < 0**: Projections are too high (players miss them consistently)
- **Target**: Mean residuals should be close to 0 for all stats

**Example interpretation:**
```
stat        mean    median   std
points      2.1     1.8     4.2    # Players beat projections by ~2.1 pts
rebounds   -0.3    -0.1     2.8    # Slight overestimation, but close
assists     1.5     1.2     3.1    # Players beat projections by ~1.5 ast
```

### 2. `summary_by_player.csv` - Player-Specific Bias
**Sort by `n` (number of games) and look for:**
- **High-volume players** with consistent biases
- **Chronic over/under-estimators** that need individual offsets

**Example:**
```
player_name    n    pts_resid_mean    reb_resid_mean
LeBron James   45   3.2               -0.8
Stephen Curry  42   1.8                0.2
```

### 3. `calibration_by_proj_decile_<stat>.csv` - Slope Bias
**Look for systematic patterns:**
- **Positive residuals in low deciles, negative in high deciles**: Underestimating low performers, overestimating high performers
- **Linear trend**: Need slope correction
- **Flat line around 0**: Good calibration

**Example (bad slope bias):**
```
decile    proj_avg    resid_mean
1         8.2         2.1        # Low projections: players beat them
5         15.1        0.3        # Middle: close
10        28.7        -1.8       # High projections: players miss them
```

### 4. `drift_by_month.csv` - Seasonal Bias
**Look for:**
- **Early months positive, late months negative**: Projections get worse over time
- **Consistent patterns**: May need month-based adjustments

### 5. `rolling_mean_<stat>.csv` - Temporal Drift
**Look for:**
- **Upward/downward trends**: Systematic bias changes over time
- **Sudden shifts**: Rule changes, injury patterns, etc.

## How to Fix Biases

### 1. **Level Bias** (mean ≠ 0)
Add constant offsets to projections:
```python
# If mean residual is +2.1 for points
projected_points_adjusted = projected_points + 2.1
```

### 2. **Slope Bias** (underestimating low, overestimating high)
Apply linear transformations:
```python
# If low projections are too low, high projections are too high
# Use calibration curve to find slope and intercept
projected_points_adjusted = intercept + slope * projected_points
```

### 3. **Player-Specific Bias**
Add individual player offsets:
```python
player_offsets = {
    "LeBron James": {"points": 3.2, "rebounds": -0.8},
    "Stephen Curry": {"points": 1.8, "rebounds": 0.2}
}
```

### 4. **Temporal Bias**
Add time-based adjustments:
```python
# Month-based offsets
month_offsets = {
    1: {"points": 1.5},   # January
    2: {"points": 1.2},   # February
    # ... etc
}
```

## Implementation Strategy

### Phase 1: Quick Fixes
1. **Add constant offsets** for level bias (easiest)
2. **Test impact** on PPS distribution
3. **Verify** residuals are now centered around 0

### Phase 2: Advanced Fixes
1. **Implement slope corrections** for calibration bias
2. **Add player-specific offsets** for chronic bias
3. **Add temporal adjustments** for drift

### Phase 3: Integration
1. **Wire corrections** into projection ingestion
2. **Apply before PPS calculation**
3. **Keep existing dampening** unchanged

## Expected Results

After fixing projection biases:
- **Mean residuals** should be close to 0 for all stats
- **PPS distribution** should be more symmetric
- **Bank win rates** should be more consistent
- **No changes needed** to existing dampening curves

## Example Workflow

```bash
# 1. Run analysis
python analyze_projection_residuals.py --timeframe weekly

# 2. Check summary_overall.csv for level bias
# 3. Check calibration curves for slope bias
# 4. Apply fixes to projections
# 5. Re-run analysis to verify
# 6. Test impact on backtest results
```

## Key Principle

**Fix the inputs (projections), not the outputs (dampening).** 

Clean projections → Better PPS symmetry → More consistent bank win rates → No need to modify your existing pricing logic.
