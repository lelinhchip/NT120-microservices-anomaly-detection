
import numpy as np
import pandas as pd


def detect_median_mad(
    df,
    history_size=30,
    min_samples=20,
    threshold=3.5,
    epsilon=1.0
):
    df = df.copy()

    df["window_start"] = pd.to_datetime(
        df["window_start"]
    )

    df = df.sort_values(
        ["caller", "callee", "window_start"]
    ).reset_index(drop=True)

    results = []

    # Xử lý riêng từng cạnh gọi dịch vụ
    groups = df.groupby(["caller", "callee"])

    for (caller, callee), group in groups:

        group = group.copy()

        latency = group["latency_median"]

        # shift(1): không sử dụng điểm hiện tại
        # để tính baseline lịch sử
        history = latency.shift(1).rolling(
            window=history_size,
            min_periods=min_samples
        )

        group["baseline_median"] = history.median()

        group["baseline_mad"] = history.apply(
            lambda x: np.nanmedian(
                np.abs(x - np.nanmedian(x))
            ),
            raw=True
        )

        # Tránh chia cho 0 hoặc MAD quá nhỏ
        denominator = (
            1.4826 * group["baseline_mad"]
        ).clip(lower=epsilon)

        group["anomaly_score"] = (
            (
                latency - group["baseline_median"]
            ) / denominator
        ).clip(lower=0)

        # Chưa đủ lịch sử thì chưa kết luận
        group["is_anomaly"] = (
            group["anomaly_score"] > threshold
        ).astype("boolean")

        group.loc[
            group["anomaly_score"].isna(),
            "is_anomaly"
        ] = pd.NA

        results.append(group)

    return pd.concat(
        results, ignore_index=True
    )
