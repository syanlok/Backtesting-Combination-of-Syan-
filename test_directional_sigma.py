#!/usr/bin/env python3
"""Test script for directional sigma system"""

import sys
import os
sys.path.append('src')

from backtesting.backtest_engine import BacktestEngine
import pandas as pd
import numpy as np

def test_directional_sigma():
    """Test the directional sigma calculation"""
    
    # Create sample data
    dates = pd.date_range('2024-01-01', periods=30, freq='D')
    
    # Sample performance data
    performance_data = pd.DataFrame({
        'Date': dates,
        'Player': ['Test Player'] * 30,
        'PTS': np.random.normal(20, 5, 30),  # Mean 20, std 5
        'REB': np.random.normal(8, 3, 30),   # Mean 8, std 3
        'AST': np.random.normal(5, 2, 30),   # Mean 5, std 2
        'STL': np.random.normal(1, 0.5, 30), # Mean 1, std 0.5
        'BLK': np.random.normal(1, 0.5, 30), # Mean 1, std 0.5
        'TO': np.random.normal(2, 1, 30),    # Mean 2, std 1
        'FG%': np.random.normal(0.45, 0.1, 30)  # Mean 0.45, std 0.1
    })
    
    # Sample odds data
    odds_data = pd.DataFrame({
        'Game Date': dates,
        'Player Name': ['Test Player'] * 30,
        'Market': ['PTS'] * 30,
        'Line': [20] * 30,
        'American Over Odds': [110] * 30,
        'American Under Odds': [110] * 30
    })
    
    # Create backtest engine
    engine = BacktestEngine(odds_data, performance_data)
    
    # Test directional sigma calculation
    print("Testing directional sigma calculation:")
    print("=" * 50)
    
    # Get player history
    player = 'Test Player'
    current_date = pd.Timestamp('2024-01-25')
    history_df = engine._get_player_history(player, current_date, n=25)
    
    print(f"Player: {player}")
    print(f"Current date: {current_date}")
    print(f"History games: {len(history_df)}")
    print()
    
    # Test different stats
    for stat in ['PTS', 'REB', 'AST', 'STOCKS', 'TO', 'FG%']:
        sigma_plus, sigma_minus = engine._directional_sigma(
            history_df, current_date, stat, 'intragame'
        )
        print(f"{stat:8}: σ+ = {sigma_plus:.3f}, σ- = {sigma_minus:.3f}")
    
    print()
    print("Expected behavior:")
    print("- σ+ and σ- should be similar for symmetric distributions")
    print("- Values should reflect the actual variance in the data")
    print("- Timeframe multipliers should be applied correctly")

if __name__ == "__main__":
    test_directional_sigma()
