# src/backtesting/backtest_engine.py
import os
import math
import pandas as pd
import numpy as np
from typing import List, Dict, Optional

from ..utils.price_dampening import PriceDampening

STATS = ['PTS', 'REB', 'AST', 'FG%', 'TO', 'STOCKS']

# 1.5% platform fee per trade (applies regardless of direction)
FEE_RATE = 0.015


class BacktestEngine:
    """Backtesting engine (uses real+synthetic data and optional external projections)."""

    def __init__(self,
                 odds_data: pd.DataFrame,
                 performance_data: pd.DataFrame,
                 projections_data: Optional[pd.DataFrame] = None,
                 stake_per_trade: float = 100.0):
        # Deduplicate oddities
        if 'Player Name' in odds_data.columns and odds_data.columns.tolist().count('Player Name') > 1:
            odds_data = odds_data.loc[:, ~odds_data.columns.duplicated()]

        self.odds_data = odds_data.copy()
        self.performance_data = performance_data.copy()
        self.projections_data = projections_data.copy() if projections_data is not None else None

        # Dates
        if 'Game Date' in self.odds_data.columns:
            self.odds_data['Game Date'] = pd.to_datetime(self.odds_data['Game Date'], errors='coerce')
        if 'Date' in self.performance_data.columns:
            self.performance_data['Date'] = pd.to_datetime(self.performance_data['Date'], errors='coerce')
        if self.projections_data is not None and 'Date' in self.projections_data.columns:
            self.projections_data['Date'] = pd.to_datetime(self.projections_data['Date'], errors='coerce')

        # Standardize perf column
        if 'Player' not in self.performance_data.columns and 'Player Name' in self.performance_data.columns:
            self.performance_data = self.performance_data.rename(columns={'Player Name': 'Player'})

        # STOCKS helper
        if 'STOCKS' not in self.performance_data.columns:
            if {'STL', 'BLK'}.issubset(self.performance_data.columns):
                self.performance_data['STOCKS'] = self.performance_data['STL'].astype(float) + self.performance_data['BLK'].astype(float)
            else:
                self.performance_data['STOCKS'] = np.nan

        # Numeric coercion
        for col in STATS:
            if col in self.performance_data.columns:
                self.performance_data[col] = pd.to_numeric(self.performance_data[col], errors='coerce')

        if self.projections_data is not None:
            self._normalize_projection_columns()

        self.stake_per_trade = float(stake_per_trade)

    # ---------- Matching ----------

    def match_games(self) -> List[Dict]:
        odds = self.odds_data.copy()
        perf = self.performance_data.copy()

        def norm(s): return str(s).strip().lower()
        odds['_player_key'] = odds['Player Name'].map(norm)
        perf['_player_key']  = perf['Player'].map(norm)

        merged = pd.merge(
            odds,
            perf,
            left_on=['_player_key','Game Date'],
            right_on=['_player_key','Date'],
            suffixes=('', '_perf'),
            how='inner'
        ).sort_values('Game Date')

        matched = []
        for _, row in merged.iterrows():
            odds_row = {
                'Player Name': row['Player Name'],
                'Game Date': row['Game Date'],
                'Opponent': row.get('Opponent', None),
                'Market': row.get('Market', None),
                'Market Stat': row.get('Market Stat', None),
                'Line': row.get('Line', None),
                'Over Prob': row.get('Over Prob', None),
                'Under Prob': row.get('Under Prob', None),
                'American Over Odds': row.get('American Over Odds', None),
                'American Under Odds': row.get('American Under Odds', None),
                'Source': row.get('Source', None)
            }
            perf_row = {
                'Player': row['Player'],
                'Date': row['Date'],
                'PTS': row.get('PTS', np.nan),
                'REB': row.get('REB', np.nan),
                'AST': row.get('AST', np.nan),
                'FG%': row.get('FG%', np.nan),
                'TO': row.get('TO', np.nan),
                'STOCKS': row.get('STOCKS', np.nan),
                'STL': row.get('STL', np.nan),
                'BLK': row.get('BLK', np.nan),
                'Source': row.get('Source_perf', row.get('Source', None)),
            }
            matched.append({'odds': odds_row, 'performance': perf_row})
        return matched

    # ---------- Projections CSV (optional) ----------

    def _normalize_projection_columns(self):
        df = self.projections_data
        rename_map = {}
        for base in ['PTS','REB','AST','TO','FG%']:
            for cand in [f'Proj_{base}', f'Projected {base}', f'{base}_Proj', f'Proj{base}']:
                if cand in df.columns:
                    rename_map[cand] = f'Proj_{base}'
                    break
        if 'Proj_STOCKS' not in df.columns:
            if 'Proj_STL' in df.columns and 'Proj_BLK' in df.columns:
                df['Proj_STOCKS'] = pd.to_numeric(df['Proj_STL'], errors='coerce') + pd.to_numeric(df['Proj_BLK'], errors='coerce')
        if rename_map:
            df.rename(columns=rename_map, inplace=True)
        self.projections_data = df

    def _get_external_projection(self, player: str, date: pd.Timestamp, timeframe: str) -> Optional[Dict[str, float]]:
        if self.projections_data is None:
            return None
        df = self.projections_data
        mask = (
            df['Player'].astype(str).str.strip().str.lower() == str(player).strip().lower()
        ) & (
            df['Date'] == date
        )
        sub = df.loc[mask]
        if sub.empty:
            return None
        row = sub.iloc[0]
        out = {}
        for s in ['PTS','REB','AST','TO','FG%','STOCKS']:
            col = f'Proj_{s}'
            if col in sub.columns and pd.notna(row[col]):
                out[s] = float(row[col])
        
        # Apply residual-based offsets to fix systematic biases (external - most conservative, monthly heavily dampened)
        # These offsets are based on analysis showing consistent underestimation/overestimation
        if 'PTS' in out:
            out['PTS'] += 0.15     # Points consistently underestimated (external most conservative, monthly heavily dampened)
        if 'AST' in out:
            out['AST'] += 0.06     # Assists consistently underestimated (external most conservative, monthly heavily dampened)
        if 'REB' in out:
            out['REB'] -= 0.02     # Rebounds slightly overestimated (external most conservative, monthly heavily dampened)
        if 'TO' in out:
            out['TO'] -= 0.01      # Turnovers slightly overestimated (external most conservative, monthly heavily dampened)
        # STOCKS and FG% are well-calibrated, no offsets needed
        
        # DEBUG: Show external projection offsets being applied
        if not hasattr(self, '_debug_external_offsets'):
            self._debug_external_offsets = 0
        if self._debug_external_offsets < 5:
            self._debug_external_offsets += 1
            print(f"[EXTERNAL_OFFSETS] {timeframe} external projections after offsets: PTS={out.get('PTS', 'N/A'):.2f}, AST={out.get('AST', 'N/A'):.2f}, REB={out.get('REB', 'N/A'):.2f}, TO={out.get('TO', 'N/A'):.2f}")
        
        return out if out else None

    # ---------- History helpers ----------

    def _get_player_history(self, player: str, before_date: pd.Timestamp, n: int = 25) -> pd.DataFrame:
        df = self.performance_data
        hist = df[(df['Player'] == player) & (df['Date'] < before_date)].sort_values('Date')
        return hist.tail(n)

    def _get_player_season_to_date(self, player: str, before_date: pd.Timestamp) -> pd.DataFrame:
        return self._get_player_history(player, before_date, n=10_000)

    def _get_future_games(self, player: str, on_or_after_date: pd.Timestamp, n: int) -> pd.DataFrame:
        df = self.performance_data
        fut = df[(df['Player'] == player) & (df['Date'] >= on_or_after_date)].sort_values('Date')
        return fut.head(n)

    # ---------- SD multipliers/floors ----------

    def _rookie_sd_multiplier(self, games_played_before: int) -> Optional[float]:
        if games_played_before < 5:
            return None
        if games_played_before < 10:
            return 0.85
        if games_played_before < 25:
            return 0.95
        return 1.0

    def _timeframe_sd_multiplier(self, timeframe: str) -> float:
        if timeframe == 'weekly':
            return 0.55
        if timeframe == 'monthly':
            return 0.4
        return 1.0

    def _directional_sigma(self, history_df: pd.DataFrame, current_date: pd.Timestamp, stat: str, timeframe: str, games_needed: int = 25, min_count: int = 6, fallback: float = 1.0) -> tuple:
        """
        Compute σ+ (for positive residuals) and σ- (for negative residual magnitudes) 
        from the last `games_needed` past games before `current_date`.
        """
        # Get past games before current date
        past = history_df[history_df['Date'] < current_date].tail(games_needed)
        if past.empty:
            return fallback, fallback
            
        # Calculate residuals for the stat
        if stat == 'STOCKS':
            # For STOCKS, we need to calculate from STL + BLK
            if 'STL' in past.columns and 'BLK' in past.columns:
                # We need projections to calculate residuals, but we don't have them in history
                # Fall back to simple standard deviation of STL + BLK
                vals = past['STL'].astype(float) + past['BLK'].astype(float)
            else:
                return fallback, fallback
        else:
            vals = past[stat].astype(float)
            
        vals = vals.dropna()
        if vals.empty:
            return fallback, fallback

        # Calculate pooled standard deviation
        pooled = vals.std(ddof=1) if len(vals) >= 2 else fallback
        
        # For now, use pooled std for both directions since we don't have historical projections
        # In a full implementation, you'd calculate residuals from historical projections vs actuals
        sigma_plus = pooled
        sigma_minus = pooled

        # Apply timeframe multipliers
        sigma_plus *= self._timeframe_sd_multiplier(timeframe)
        sigma_minus *= self._timeframe_sd_multiplier(timeframe)
        
        # Apply rookie multiplier if applicable
        games_played = len(past)
        mult_rookie = self._rookie_sd_multiplier(games_played)
        if mult_rookie is not None:
            sigma_plus *= mult_rookie
            sigma_minus *= mult_rookie

        # Small floors to avoid division by ~0
        sigma_plus = float(max(sigma_plus, 1e-6))
        sigma_minus = float(max(sigma_minus, 1e-6))
        return sigma_plus, sigma_minus

    def _std_from_last_25(self, player: str, before_date: pd.Timestamp, stat: str, timeframe: str) -> Optional[float]:
        df_all = self.performance_data
        prior_all = df_all[(df_all['Player'] == player) & (df_all['Date'] < before_date)].sort_values('Date')
        games_played = len(prior_all)
        mult_rookie = self._rookie_sd_multiplier(games_played)
        if mult_rookie is None:
            return None

        hist = prior_all.tail(25)
        if len(hist) == 0:
            base = 0.02 if stat == 'FG%' else 0.2
        else:
            if stat == 'STOCKS':
                vals = (hist['STL'].astype(float) + hist['BLK'].astype(float))
            else:
                vals = hist[stat].astype(float)
            base = float(vals.std(ddof=1)) if len(vals) > 1 else 1e-6

        if stat == 'FG%':
            base = max(base, 0.02)
        else:
            base = max(base, 0.2)

        base *= mult_rookie
        base *= self._timeframe_sd_multiplier(timeframe)
        return float(base)

    # ---------- Odds helpers (μ = L − z·σ) ----------

    @staticmethod
    def _american_to_prob(american: float) -> Optional[float]:
        if pd.isna(american):
            return None
        a = float(american)
        if a > 0:
            return 100.0 / (a + 100.0)
        else:
            return (-a) / ((-a) + 100.0)

    @staticmethod
    def _renormalize(p_over: Optional[float], p_under: Optional[float]) -> Optional[float]:
        """Remove vig: return normalized over probability if both present; otherwise best guess."""
        if p_over is None and p_under is None:
            return None
        if p_over is not None and p_under is not None and p_over > 0 and p_under > 0:
            s = p_over + p_under
            if s > 0:
                return p_over / s
        # fallback: trust p_over if present; else infer from p_under
        if p_over is not None:
            return p_over
        return 1.0 - p_under if p_under is not None else None

    # Acklam's inverse normal CDF approximation
    @staticmethod
    def _inv_norm_cdf(p: float) -> float:
        a = [ -3.969683028665376e+01,  2.209460984245205e+02, -2.759285104469687e+02,
               1.383577518672690e+02, -3.066479806614716e+01,  2.506628277459239e+00 ]
        b = [ -5.447609879822406e+01,  1.615858368580409e+02, -1.556989798598866e+02,
               6.680131188771972e+01, -1.328068155288572e+01 ]
        c = [ -7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
              -2.549732539343734e+00,  4.374664141464968e+00,  2.938163982698783e+00 ]
        d = [  7.784695709041462e-03,  3.224671290700398e-01,  2.445134137142996e+00,
               3.754408661907416e+00 ]
        plow, phigh = 0.02425, 1 - 0.02425

        if p < plow:
            q = math.sqrt(-2 * math.log(p))
            return (((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / \
                   ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1)
        elif p > phigh:
            q = math.sqrt(-2 * math.log(1 - p))
            return -(((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / \
                     ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1)
        else:
            q = p - 0.5
            r = q * q
            return (((((a[0]*r + a[1])*r + a[2])*r + a[3])*r + a[4])*r + a[5]) * q / \
                   (((((b[0]*r + b[1])*r + b[2])*r + b[3])*r + b[4])*r + 1)

    def _odds_over_probability(self, odds_row: Dict) -> Optional[float]:
        """Return normalized Over probability from either pre-parsed probs or American odds."""
        p_over = odds_row.get('Over Prob')
        p_under = odds_row.get('Under Prob')

        if pd.notna(p_over) or pd.notna(p_under):
            p = self._renormalize(
                float(p_over) if pd.notna(p_over) else None,
                float(p_under) if pd.notna(p_under) else None
            )
            return p

        over_odds = odds_row.get('American Over Odds')
        under_odds = odds_row.get('American Under Odds')
        p_over0 = self._american_to_prob(over_odds)
        p_under0 = self._american_to_prob(under_odds)
        return self._renormalize(p_over0, p_under0)

    # ---------- Projection models ----------

    def _project_intragame_from_odds(self, odds_row: Dict, player: str, game_date: pd.Timestamp) -> Dict[str, float]:
        """Use μ = L − z·σ (from market) for the stat with a line; fill others with season averages."""
        market_stat = odds_row.get('Market Stat')
        market_line = odds_row.get('Line')

        season = self._get_player_season_to_date(player, game_date)
        recent = self._get_player_history(player, game_date, n=25)

        def season_avg(col, default):
            return float(season[col].mean()) if col in season and len(season) else default

        # Which stat has a line?
        m = (market_stat or '').upper()
        stat_from_market = None
        if 'PTS' in m or 'POINT' in m:
            stat_from_market = 'PTS'
        elif 'REB' in m:
            stat_from_market = 'REB'
        elif 'AST' in m:
            stat_from_market = 'AST'

        # Compute μ = L - z·σ if possible
        if stat_from_market is not None and market_line is not None and not pd.isna(market_line):
            # σ from last-25 (intragame timeframe multiplier = 1.0)
            sigma = self._std_from_last_25(player, game_date, stat_from_market, 'intragame')
            p_over = self._odds_over_probability(odds_row)
            mu = None
            if sigma is not None and sigma > 0 and p_over is not None and 0.0 < p_over < 1.0:
                # If L is the level where P(X > L) = p_over, then P(X <= L) = 1 - p_over
                zline = self._inv_norm_cdf(1.0 - float(p_over))
                mu = float(market_line) - zline * float(sigma)
            else:
                # Fallback: use the line directly if we can't compute z
                mu = float(market_line)

            proj = {stat_from_market: mu}
            # Fill the other two with season averages
            for stat in ['PTS','REB','AST']:
                if stat not in proj:
                    proj[stat] = season_avg(stat, 0.0)
        else:
            # No usable market line; fallback to season averages for PTS/REB/AST
            proj = {s: season_avg(s, 0.0) for s in ['PTS','REB','AST']}

        # Add FG%, TO, STOCKS from season averages
        proj['FG%'] = season_avg('FG%', 0.45)
        proj['TO']  = season_avg('TO', 2.5)
        proj['STOCKS'] = season_avg('STL', 1.0) + season_avg('BLK', 1.0)
        
        # Apply residual-based offsets to fix systematic biases (intragame - moderate, teensy reduced)
        # These offsets are based on analysis showing consistent underestimation/overestimation
        if 'PTS' in proj:
            proj['PTS'] += 1.1      # Points consistently underestimated (intragame moderate, teensy reduced)
        if 'AST' in proj:
            proj['AST'] += 0.45     # Assists consistently underestimated (intragame moderate, teensy reduced)
        if 'REB' in proj:
            proj['REB'] -= 0.13     # Rebounds slightly overestimated (intragame moderate, teensy reduced)
        if 'TO' in proj:
            proj['TO'] -= 0.07      # Turnovers slightly overestimated (intragame moderate, teensy reduced)
        # STOCKS and FG% are well-calibrated, no offsets needed
        
        # DEBUG: Show intragame offsets being applied
        if not hasattr(self, '_debug_intragame_offsets'):
            self._debug_intragame_offsets = 0
        if self._debug_intragame_offsets < 5:
            self._debug_intragame_offsets += 1
            print(f"[INTRAGAME_OFFSETS] intragame projections after offsets: PTS={proj.get('PTS', 'N/A'):.2f}, AST={proj.get('AST', 'N/A'):.2f}, REB={proj.get('REB', 'N/A'):.2f}, TO={proj.get('TO', 'N/A'):.2f}")
        
        return proj

    def _project_blend(self, player: str, date: pd.Timestamp, recent_n: int, timeframe: str) -> Dict[str, float]:
        """0.6 season + 0.4 recent blend for weekly/monthly projections with residual-based offsets."""
        season = self._get_player_season_to_date(player, date)
        recent = self._get_player_history(player, date, n=recent_n)

        def mean_or0(df, col):
            return float(df[col].mean()) if col in df and len(df) else 0.0

        proj = {}
        for stat in ['PTS','REB','AST','FG%','TO']:
            proj[stat] = 0.6*mean_or0(season, stat) + 0.4*mean_or0(recent, stat)
        proj['STOCKS'] = 0.6*(mean_or0(season,'STL')+mean_or0(season,'BLK')) + 0.4*(mean_or0(recent,'STL')+mean_or0(recent,'BLK'))
        
        # Apply residual-based offsets to fix systematic biases (weekly/monthly - conservative, teensy reduced)
        # These offsets are based on analysis showing consistent underestimation/overestimation
        proj['PTS'] += 0.9      # Points consistently underestimated (weekly/monthly conservative, teensy reduced)
        proj['AST'] += 0.35     # Assists consistently underestimated (weekly/monthly conservative, teensy reduced)
        proj['REB'] -= 0.1      # Rebounds slightly overestimated (weekly/monthly conservative, teensy reduced)
        proj['TO'] -= 0.05      # Turnovers slightly overestimated (weekly/monthly conservative, teensy reduced)
        # STOCKS and FG% are well-calibrated, no offsets needed
        
        # DEBUG: Show offsets being applied
        if not hasattr(self, '_debug_offsets'):
            self._debug_offsets = 0
        if self._debug_offsets < 5:
            self._debug_offsets += 1
            print(f"[OFFSETS] {timeframe} projections after offsets: PTS={proj.get('PTS', 'N/A'):.2f}, AST={proj.get('AST', 'N/A'):.2f}, REB={proj.get('REB', 'N/A'):.2f}, TO={proj.get('TO', 'N/A'):.2f}")
        
        return proj

    # ---------- PPS (z-scores) ----------
    # NOTE: position-aware per your rule:
    #   Long:
    #     - For TO:            (projection - actual)/std    (fewer TO better)
    #     - For all others:    (actual - projection)/std
    #   Short:
    #     - For TO:            (actual - projection)/std    (opposite of long)
    #     - For all others:    (projection - actual)/std

    def _compute_zscores(self,
                         player: str,
                         date: pd.Timestamp,
                         projection: Dict[str,float],
                         actual: Dict[str,float],
                         timeframe: str,
                         position: str) -> Optional[Dict[str,float]]:
        """Calculate z-scores using directional sigmas (σ+ for r>0, σ- for r<0)."""
        zs = {}
        
        # Get player history for residual-based sigma calculation
        history_df = self._get_player_history(player, date, n=25)
        if history_df.empty:
            return None
            
        # Calculate residuals for each stat
        for stat in STATS:
            if (stat not in projection) or (stat not in actual) or pd.isna(actual[stat]):
                continue
                
            # Calculate residual based on position and stat type
            if position == 'long':
                if stat == 'TO':
                    # For turnovers, higher projected is worse, so use (projected - actual)
                    residual = projection[stat] - actual[stat]
                else:
                    # For other stats, higher actual is better, so use (actual - projected)
                    residual = actual[stat] - projection[stat]
            else:  # short
                if stat == 'TO':
                    # For turnovers, higher projected is worse, so use (actual - projected) for short
                    residual = actual[stat] - projection[stat]
                else:
                    # For other stats, higher actual is worse for short, so use (projected - actual)
                    residual = projection[stat] - actual[stat]
            
            # Get directional sigma
            sigma_plus, sigma_minus = self._directional_sigma(history_df, date, stat, timeframe, games_needed=25, min_count=6)
            
            # Use appropriate sigma based on residual sign
            if residual >= 0:
                z = residual / sigma_plus
            else:
                z = residual / sigma_minus
                
            zs[stat] = z
            
        return zs

    # ---------- Simulation ----------

    def simulate_trade(self,
                       projection: Dict[str,float],
                       actual: Dict[str,float],
                       old_price: float,
                       position: str,
                       strategy: str,
                       timeframe: str,
                       player: Optional[str] = None,
                       date: Optional[pd.Timestamp] = None,
                       opponent: Optional[str] = None) -> Dict:
        # weights
        weights = {
            'PTS': 0.475,
            'REB': 0.15,
            'AST': 0.15,
            'STOCKS': 0.075,
            'FG%': 0.10,
            'TO': 0.05
        }

        # position-aware z-scores
        z_scores = self._compute_zscores(player, date, projection, actual, timeframe, position)
        if z_scores is None or not z_scores:
            return {}

        # PPS (weighted sum)
        raw_pps = 0.0
        for stat, w in weights.items():
            if stat in z_scores:
                raw_pps += w * z_scores[stat]
        
        # Debug output for first few trades to validate directional sigma
        if not hasattr(self, '_debug_directional'):
            self._debug_directional = 0
        if self._debug_directional < 5:
            self._debug_directional += 1
            print(f"[DIRECTIONAL] {timeframe} {position} {player}: PPS={raw_pps:.3f}, Z-scores={dict((k, round(v,3)) for k,v in z_scores.items() if k in weights)}")

        # Dampening
        damp = PriceDampening.dampen_delta(raw_pps, strategy, timeframe)

        # Price update
        new_price = PriceDampening.calculate_final_price(old_price, damp)

        # Percent move (no fee)
        price_change_pct = (new_price - old_price) / old_price * 100.0

        # Bank vs user P&L (no fee yet)
        if position == 'long':
            bank_pnl_pct_no_fee = -price_change_pct
        else:
            bank_pnl_pct_no_fee = price_change_pct

        bank_pnl_dollars_no_fee = bank_pnl_pct_no_fee / 100.0 * self.stake_per_trade

        # Apply 1.5% fee of stake (user pays; bank collects)
        fee_dollars = self.stake_per_trade * FEE_RATE
        bank_pnl_dollars = bank_pnl_dollars_no_fee + fee_dollars
        user_pnl_dollars = -bank_pnl_dollars  # zero-sum including fee

        # Convert back to pct for reporting
        bank_pnl_pct = (bank_pnl_dollars / self.stake_per_trade) * 100.0

        return {
            'strategy': strategy,
            'timeframe': timeframe,
            'position': position,
            'player': player,
            'date': date,
            'opponent': opponent,
            'old_price': old_price,
            'new_price': new_price,
            'raw_pps': raw_pps,
            'dampened_delta': damp,
            'z_scores': z_scores,
            'price_change_pct': price_change_pct,              # excludes fee (price-only move)
            'bank_pnl_pct_no_fee': bank_pnl_pct_no_fee,        # diagnostic
            'bank_pnl_dollars_no_fee': bank_pnl_dollars_no_fee,# diagnostic
            'fee_dollars': fee_dollars,                        # 1.5% of stake
            'bank_pnl_pct': bank_pnl_pct,                      # includes fee
            'bank_pnl_dollars': bank_pnl_dollars,              # includes fee
            'user_pnl_dollars': user_pnl_dollars,              # includes fee
        }

    # ---------- PPS histogram utilities ----------

    def _pps_histogram(self, df: pd.DataFrame, low: float = -2.0, high: float = 2.0, step: float = 0.25) -> pd.DataFrame:
        """
        Build a frequency table of RAW PPS values using rounded bins centered every `step`
        from `low` to `high`. Values outside the range are counted in '<low' and '>high'.
        """
        arr = df['raw_pps'].dropna().to_numpy()
        if arr.size == 0:
            return pd.DataFrame(columns=['bin', 'count'])

        centers = np.round(np.arange(low, high + 1e-12, step), 2)
        edges = np.round(np.arange(low - step/2.0, high + step/2.0 + 1e-12, step), 6)

        cats = pd.cut(arr, bins=edges, labels=centers, include_lowest=True, right=False)
        counts = pd.Series(cats).value_counts().sort_index()

        below = int((arr < edges[0]).sum())
        above = int((arr >= edges[-1]).sum())

        rows = [{'bin': float(c), 'count': int(counts.get(c, 0))} for c in centers]
        rows.insert(0, {'bin': f'(< {low:.2f})', 'count': below})
        rows.append({'bin': f'(> {high:.2f})', 'count': above})
        out = pd.DataFrame(rows)
        return out

    def _print_pps_histogram_and_save(self, df: pd.DataFrame, strategy: str, timeframe: str, position: str,
                                      low: float = -2.0, high: float = 2.0, step: float = 0.25) -> None:
        os.makedirs('results', exist_ok=True)
        hist_df = self._pps_histogram(df, low=low, high=high, step=step)

        print("\nPPS FREQUENCY (weighted raw z, rounded bins centered every "
              f"{step:.2f} from {low:+.2f} to {high:+.2f})")
        print("----------------------------------------------------------------")
        if not hist_df.empty:
            for _, r in hist_df.iterrows():
                b = r['bin']
                label = f"{b:+.2f}" if isinstance(b, (float, int, np.floating)) else str(b)
                print(f"{label:>8} : {int(r['count']):>7}")
        else:
            print("(no PPS values found)")

        outpath = f"results/pps_hist_{strategy}_{timeframe}_{position}.csv"
        hist_df.to_csv(outpath, index=False)
        print(f"(Saved PPS histogram to {outpath})")

    # ---------- Entry ----------

    def run_backtest(self, strategy: str, timeframe: str, position: str) -> pd.DataFrame:
        if strategy not in ('conservative','aggressive'):
            raise ValueError("strategy must be 'conservative' or 'aggressive'")
        if timeframe not in ('intragame','weekly','monthly'):
            raise ValueError("timeframe must be 'intragame','weekly','monthly'")
        if position not in ('long','short','both'):
            raise ValueError("position must be 'long','short', or 'both'")

        print(f"Attempting to match {len(self.odds_data)} odds records with {len(self.performance_data)} performance records...")
        matched = self.match_games()
        print(f"Successfully matched {len(matched)} games")

        results = []
        for m in matched:
            odds_row = m['odds']
            perf_row = m['performance']
            player = perf_row['Player']
            date = perf_row['Date']
            opponent = odds_row.get('Opponent', None)

            # External projection override?
            ext = self._get_external_projection(player, date, timeframe)
            proj = None

            if timeframe == 'intragame':
                proj = ext if ext is not None else self._project_intragame_from_odds(odds_row, player, date)
                actual = {
                    'PTS': float(perf_row['PTS']),
                    'REB': float(perf_row['REB']),
                    'AST': float(perf_row['AST']),
                    'FG%': float(perf_row['FG%']),
                    'TO':  float(perf_row['TO']),
                    'STOCKS': float(perf_row['STOCKS']),
                }
            elif timeframe == 'weekly':
                proj = ext if ext is not None else self._project_blend(player, date, recent_n=3, timeframe='weekly')
                fut = self._get_future_games(player, date, n=3)
                if len(fut) < 3:
                    continue
                actual = {
                    'PTS': float(fut['PTS'].mean()),
                    'REB': float(fut['REB'].mean()),
                    'AST': float(fut['AST'].mean()),
                    'FG%': float(fut['FG%'].mean()),
                    'TO':  float(fut['TO'].mean()),
                    'STOCKS': float((fut['STL'] + fut['BLK']).mean()),
                }
            else:
                proj = ext if ext is not None else self._project_blend(player, date, recent_n=12, timeframe='monthly')
                fut = self._get_future_games(player, date, n=12)
                if len(fut) < 12:
                    continue
                actual = {
                    'PTS': float(fut['PTS'].mean()),
                    'REB': float(fut['REB'].mean()),
                    'AST': float(fut['AST'].mean()),
                    'FG%': float(fut['FG%'].mean()),
                    'TO':  float(fut['TO'].mean()),
                    'STOCKS': float((fut['STL'] + fut['BLK']).mean()),
                }

            positions = ['long','short'] if position == 'both' else [position]
            for pos in positions:
                trade = self.simulate_trade(
                    proj, actual, 25.0, pos, strategy, timeframe,
                    player=player, date=date, opponent=opponent
                )
                if trade:
                    results.append(trade)

        print(f"Total trades: {len(results)}")
        df = pd.DataFrame(results)

        # Win rate & P&L WITH FEE
        win_rate = (df['bank_pnl_pct'] > 0).mean() * 100.0
        print(f"Bank win rate: {win_rate:.1f}%")
        avg_pct = df['bank_pnl_pct'].mean()
        print(f"Average bank P&L (pct): {avg_pct:.2f}%")
        avg_usd = df['bank_pnl_dollars'].mean()
        print(f"Average bank P&L ($/trade @stake={self.stake_per_trade:.0f}): {avg_usd:.2f}")
        total_bank = df['bank_pnl_dollars'].sum()
        print(f"Total bank P&L ($): {total_bank:.2f}")

        # PPS Histogram print + CSV
        self._print_pps_histogram_and_save(df, strategy=strategy, timeframe=timeframe, position=position,
                                           low=-2.0, high=2.0, step=0.25)

        return df
