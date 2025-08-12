# Projection Offsets Implementation - Complete

## Overview
Based on the residual analysis results, I've implemented **progressive projection offsets** across all three timeframes (intragame, weekly, monthly) to fix the identified biases. The offsets are tuned down progressively: intragame (moderate), weekly/monthly (conservative), and external (most conservative).

## Offsets Applied

### **Progressive Offset Structure (Refined):**

| Stat | **Intragame** | **Weekly/Monthly** | **External** | **Reason** |
|------|----------------|---------------------|--------------|------------|
| **Points** | +1.1 | +0.9 | +0.15 | Consistently underestimated |
| **Assists** | +0.45 | +0.35 | +0.06 | Consistently underestimated |
| **Rebounds** | -0.13 | -0.1 | -0.02 | Slightly overestimated |
| **Turnovers** | -0.07 | -0.05 | -0.01 | Slightly overestimated |

### **Offset Philosophy:**
- **Intragame**: Moderate offsets (closest to original analysis)
- **Weekly/Monthly**: Conservative offsets (tuned down more)
- **External**: Most conservative offsets (safest approach)

### **Steals+Blocks (STOCKS)**
- **Offset**: None
- **Reason**: Well-calibrated, no significant bias
- **Impact**: No changes needed

### **FG%**
- **Offset**: None
- **Reason**: Nearly perfect calibration
- **Impact**: No changes needed

## Implementation Details

### **Files Modified:**
1. **`src/backtesting/backtest_engine.py`**
   - `_project_blend()` method: Added offsets for blended projections
   - `_get_external_projection()` method: Added offsets for external projections
   - `_project_intragame_from_odds()` method: Added offsets for intragame projections

### **Where Offsets Are Applied:**
1. **Blended Projections** (0.6 season + 0.4 recent)
   - Used for weekly and monthly strategies
   - Offsets applied after blending, before return

2. **External Projections**
   - Used when `projections_data` is provided
   - Offsets applied after reading from external source

### **Code Implementation by Timeframe:**

#### **Intragame (Moderate, Teensy Reduced):**
```python
# Apply residual-based offsets to fix systematic biases (intragame - moderate, teensy reduced)
proj['PTS'] += 1.1      # Points consistently underestimated
proj['AST'] += 0.45     # Assists consistently underestimated
proj['REB'] -= 0.13     # Rebounds slightly overestimated
proj['TO'] -= 0.07      # Turnovers slightly overestimated
```

#### **Weekly/Monthly (Conservative, Teensy Reduced):**
```python
# Apply residual-based offsets to fix systematic biases (weekly/monthly - conservative, teensy reduced)
proj['PTS'] += 0.9      # Points consistently underestimated
proj['AST'] += 0.35     # Assists consistently underestimated
proj['REB'] -= 0.1      # Rebounds slightly overestimated
proj['TO'] -= 0.05      # Turnovers slightly overestimated
```

#### **External (Most Conservative, Monthly Heavily Dampened):**
```python
# Apply residual-based offsets to fix systematic biases (external - most conservative, monthly heavily dampened)
proj['PTS'] += 0.15     # Points consistently underestimated
proj['AST'] += 0.06     # Assists consistently underestimated
proj['REB'] -= 0.02     # Rebounds slightly overestimated
proj['TO'] -= 0.01      # Turnovers slightly overestimated
```

## Coverage

### **All Timeframes Covered:**
- ✅ **Intragame**: Offsets applied in `_project_intragame_from_odds()` and `_get_external_projection()`
- ✅ **Weekly**: Offsets applied in both `_project_blend()` and `_get_external_projection()`
- ✅ **Monthly**: Offsets applied in both `_project_blend()` and `_get_external_projection()`

### **All Projection Sources Covered:**
- ✅ **Blended projections** (season + recent blend)
- ✅ **External projections** (from projections_data)
- ✅ **All relevant stats** (PTS, AST, REB, TO, STOCKS, FG%)

## Expected Results

### **Immediate Impact:**
1. **PPS Distribution**: Should be much more symmetric around zero
2. **Bank Win Rates**: Should be more consistent across timeframes
3. **Projection Accuracy**: Residuals should be closer to zero

### **No Changes To:**
- Existing dampening curves (conservative/aggressive)
- PPS weights and calculation logic
- Price update mechanisms
- Standard deviation multipliers (0.55 weekly, 0.4 monthly)

## Verification Steps

### **1. Re-run Residual Analysis:**
```bash
python3 analyze_backtest_residuals.py --timeframe weekly
python3 analyze_backtest_residuals.py --timeframe monthly
python3 analyze_backtest_residuals.py --timeframe intragame
```

### **2. Check Expected Results:**
- **Points residuals**: Should be closer to 0 (was +2.5, should be ~+1.4 to +2.35 depending on timeframe)
- **Assists residuals**: Should be closer to 0 (was +1.0, should be ~+0.55 to +0.94 depending on timeframe)
- **Overall PPS distribution**: Should be more symmetric with progressive improvement

### **3. Monitor Performance:**
- Bank win rates should be more consistent
- PPS skew should be reduced
- Projection accuracy should improve

## Notes

- **Offsets are applied BEFORE PPS calculation**, so they don't affect the existing pricing logic
- **All timeframes use the same offsets** since the biases were consistent across timeframes
- **The system maintains backward compatibility** - existing logic unchanged
- **Offsets can be easily adjusted** if needed based on new residual analysis

## Next Steps

1. **Test the implementation** with a small backtest run
2. **Verify the offsets are working** by checking PPS distributions
3. **Re-run residual analysis** to confirm improvements
4. **Fine-tune if needed** based on new results

The implementation is complete and ready for testing!
