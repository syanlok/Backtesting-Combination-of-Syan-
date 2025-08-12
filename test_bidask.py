#!/usr/bin/env python3
"""Test script for bid-ask threshold adjustment"""

from pricing.bidask_threshold import BidAskThreshold

def test_bidask():
    # Test with sample config
    bidask = BidAskThreshold("config/pps_bidask.json")
    
    # Test cases
    test_cases = [
        ("intragame", 0.5, "long"),
        ("intragame", 0.5, "short"),
        ("weekly", -0.3, "long"),
        ("weekly", -0.3, "short"),
        ("monthly", 1.2, "long"),
        ("monthly", 1.2, "short"),
    ]
    
    print("Testing bid-ask adjustment:")
    print("=" * 50)
    
    for timeframe, pps, position in test_cases:
        adjusted = bidask.adjust(timeframe, pps, position, pps_is_percent=False)
        print(f"TF: {timeframe:8} | PPS: {pps:6.2f} | Pos: {position:5} | Adjusted: {adjusted:8.3f}")
    
    print("\nExpected behavior:")
    print("- Long positions: adjusted = (pps - mu) - b")
    print("- Short positions: adjusted = (pps - mu) + b")
    print("- This creates symmetric hurdles for bank win rate")

if __name__ == "__main__":
    test_bidask()
