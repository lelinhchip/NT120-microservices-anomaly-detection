
from pathlib import Path

import numpy as np
import pandas as pd

rng = np.random.default_rng(2026)

timestamps = pd.date_range(
    start="2026-02-01",
    periods=360,
    freq="1min"
)

edges = [
    ("Frontend", "Order", 50),
    ("Order", "Payment", 80),
    ("Order", "Inventory", 60),
    ("Payment", "Database", 30),
    ("Inventory", "Database", 40),
    ("Frontend", "Auth", 35)
]

rows = []
labels = []

for caller, callee, base_latency in edges:

    for i, timestamp in enumerate(timestamps):

        latency = max(
            1, rng.normal(base_latency, 3)
        )

        anomaly_type = "normal"

        # Validation: bất thường tăng đột biến
        if callee == "Payment" and 140 <= i < 145:
            latency += 60
            anomaly_type = "spike"

        # Test: tăng đột biến
        if callee == "Payment" and 190 <= i < 195:
            latency += 150
            anomaly_type = "spike"

        # Test: tăng dần
        if callee == "Inventory" and 220 <= i < 250:
            latency += (i - 219) * 2
            anomaly_type = "gradual"

        # Test: bất thường kéo dài
        if caller == "Payment" and 260 <= i < 300:
            latency += 40
            anomaly_type = "sustained"

        # Test: bất thường gián đoạn
        if callee == "Auth" and i in [
            310, 311, 320, 321, 330, 331
        ]:
            latency += 60
            anomaly_type = "intermittent"

        key = {
            "window_start": timestamp,
            "caller": caller,
            "callee": callee
        }

        rows.append({
            **key,
            "latency_median": round(latency, 2)
        })

        labels.append({
            **key,
            "ground_truth": int(
                anomaly_type != "normal"
            ),
            "anomaly_type": anomaly_type
        })

df = pd.DataFrame(rows)
label_df = pd.DataFrame(labels)

output_dir = Path("data/sample")
output_dir.mkdir(parents=True, exist_ok=True)

df.to_csv(
    output_dir / "advanced_latency.csv",
    index=False
)

label_df.to_csv(
    output_dir / "advanced_labels.csv",
    index=False
)

print("Total observations:", len(df))
print("\nAnomaly distribution:")
print(label_df["anomaly_type"].value_counts())
