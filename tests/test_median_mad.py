
import numpy as np
import pandas as pd

from src.detection.median_mad import detect_median_mad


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


# Test 1: Latency bình thường
def test_normal_latency():
    df = create_data([50] * 40)
    result = detect_median_mad(df)

    assert not bool(result.iloc[-1]["is_anomaly"])


# Test 2: Latency tăng đột biến
def test_latency_spike():
    df = create_data([50] * 30 + [450])
    result = detect_median_mad(df)

    assert bool(result.iloc[-1]["is_anomaly"])


# Test 3: MAD bằng 0
def test_zero_mad():
    df = create_data([50] * 30 + [450])
    result = detect_median_mad(df)

    assert np.isfinite(
        result.iloc[-1]["anomaly_score"]
    )


# Test 4: Không đủ dữ liệu lịch sử
def test_insufficient_history():
    df = create_data([50] * 10)
    result = detect_median_mad(df)

    assert result["anomaly_score"].isna().all()
    assert result["is_anomaly"].isna().all()


# Test 5: Không sử dụng dữ liệu tương lai
def test_no_future_leakage():
    df = create_data([50] * 40)

    original = detect_median_mad(df)

    df.loc[39, "latency_median"] = 9999

    modified = detect_median_mad(df)

    pd.testing.assert_series_equal(
        original["anomaly_score"].iloc[:39],
        modified["anomaly_score"].iloc[:39]
    )


# Test 6: Không dùng điểm hiện tại tính baseline
def test_no_current_leakage():
    df = create_data([50] * 30 + [450])
    result = detect_median_mad(df)

    assert result.iloc[-1]["baseline_median"] == 50
    assert result.iloc[-1]["baseline_mad"] == 0
