# pricing/bidask_threshold.py
import json, os

class BidAskThreshold:
    def __init__(self, path="config/pps_bidask.json"):
        if not os.path.exists(path):
            raise FileNotFoundError(f"Missing {path}. Run calibration/learn_bidask_from_pps.py first.")
        self.cfg = json.load(open(path, "r"))

    def adjust(self, timeframe: str, pps_value: float, position: str, pps_is_percent: bool) -> float:
        """
        Center by mu (NO scaling), then apply symmetric ±b in matching units.
        If pps_is_percent is True, the math is performed in percent units.
        """
        tf = timeframe.lower()
        if tf not in self.cfg:
            raise KeyError(f"No mu/b for timeframe '{tf}' in config.")
        mu = float(self.cfg[tf]["mu"])
        b  = float(self.cfg[tf]["b"])

        x = pps_value - mu  # center only

        if pps_is_percent:
            x *= 100.0
            b_units = b * 100.0
        else:
            b_units = b

        if position.lower() == "long":
            return x - b_units
        else:
            return x + b_units
