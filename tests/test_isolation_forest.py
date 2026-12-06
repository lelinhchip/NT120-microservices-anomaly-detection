
import numpy as np
import pandas as pd

from src.detection.isolation_forest import (
    detect_isolation_forest
)


def create_data(latencies):
    return pd.DataFrame({
        "window_start": pd.date_range(
            "2026-01-01",
            periods=len(latencies),
            freq="1min"
        ),
        "caller": "A",
        "callee": "B",
        "latency_median": latencies
    })


# Test 1: Phát hiện latency tăng đột biến
def test_latency_spike():

    rng = np.random.default_rng(42)

    history = rng.normal(50, 3, 100)

    df = create_data(
        list(history) + [50, 450]
    )

    result = detect_isolation_forest(
        df,
        train_end=df.iloc[100]["window_start"]
    )

    assert bool(result.iloc[-1]["is_anomaly"])


# Test 2: Không đủ dữ liệu huấn luyện
def test_insufficient_training_data():

    df = create_data([50] * 15)

    result = detect_isolation_forest(
        df,
        train_end=df.iloc[10]["window_start"],
        min_samples=20
    )

    assert result["anomaly_score"].isna().all()
    assert result["is_anomaly"].isna().all()


# Test 3: Không chấm điểm tập train
def test_training_rows_not_scored():

    df = create_data(
        [48, 49, 50, 51, 52] * 20
    )

    train_end = df.iloc[60]["window_start"]

    result = detect_isolation_forest(
        df,
        train_end=train_end
    )

    train = result[
        result["window_start"] < train_end
    ]

    assert train["anomaly_score"].isna().all()


# Test 4: Có thể tái lập kết quả
def test_reproducibility():

    df = create_data(
        [48, 49, 50, 51, 52] * 20
    )

    train_end = df.iloc[60]["window_start"]

    result1 = detect_isolation_forest(
        df,
        train_end=train_end,
        random_state=42
    )

    result2 = detect_isolation_forest(
        df,
        train_end=train_end,
        random_state=42
    )

    pd.testing.assert_series_equal(
        result1["anomaly_score"],
        result2["anomaly_score"]
    )


# Test 5: Không sử dụng tương lai
def test_no_future_leakage():

    df = create_data(
        [48, 49, 50, 51, 52] * 20
    )

    train_end = df.iloc[60]["window_start"]

    original = detect_isolation_forest(
        df,
        train_end=train_end
    )

    modified_df = df.copy()

    modified_df.loc[
        99, "latency_median"
    ] = 9999

    modified = detect_isolation_forest(
        modified_df,
        train_end=train_end
    )

    pd.testing.assert_series_equal(
        original["anomaly_score"].iloc[:99],
        modified["anomaly_score"].iloc[:99]
    )
