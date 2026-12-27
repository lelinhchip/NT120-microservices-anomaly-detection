
from pathlib import Path

import numpy as np
import pandas as pd

rng = np.random.default_rng(42)

timestamps = pd.date_range(
    start="2026-01-01",
    periods=120,
    freq="1min"
)

edges = [
    ("Frontend", "Order", 50),
    ("Order", "Payment", 80),
    ("Order", "Inventory", 60),
    ("Payment", "Database", 30),
]

rows = []

for caller, callee, base_latency in edges:

    for i, timestamp in enumerate(timestamps):

        latency = max(
            1, rng.normal(base_latency, 3)
        )

        # Tạo bất thường có kiểm soát
        if callee == "Payment" and 80 <= i < 90:
            latency += 200

        rows.append({
            "window_start": timestamp,
            "caller": caller,
            "callee": callee,
            "latency_median": round(latency, 2)
        })

df = pd.DataFrame(rows)

output = Path("data/sample/synthetic_latency.csv")
output.parent.mkdir(parents=True, exist_ok=True)

df.to_csv(output, index=False)

print(df.head())
print("Total rows:", len(df))
print("Saved to:", output)
