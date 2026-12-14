import pandas as pd
import pytest

from src.detection.service_aware import (
    run_detector_by_service
)

from src.detection.median_mad import (
    detect_median_mad
)


def make_data():

    records = []

    for service, latency in [
        ("S1", 10.0),
        ("S2", 100.0)
    ]:

        for i in range(30):

            records.append({
                "service": service,
                "caller": "A",
                "callee": "B",
                "window_start": (
                    pd.Timestamp("1970-01-01")
                    + pd.Timedelta(minutes=i)
                ),
                "window_start_ms": i * 60000,
                "latency_median": latency
            })

    return pd.DataFrame(records)


def test_service_isolation():

    data = make_data()

    result = run_detector_by_service(
        detect_median_mad,
        data,
        history_size=20,
        min_samples=10
    )

    s1 = result[
        result["service"] == "S1"
    ]

    s2 = result[
        result["service"] == "S2"
    ]

    assert (
        s1["baseline_median"]
        .dropna() == 10
    ).all()

    assert (
        s2["baseline_median"]
        .dropna() == 100
    ).all()

    assert len(result) == len(data)


def test_duplicate_keys_rejected():

    data = make_data()

    data = pd.concat(
        [data, data.iloc[[0]]],
        ignore_index=True
    )

    with pytest.raises(ValueError):

        run_detector_by_service(
            detect_median_mad,
            data
        )


def test_empty_input_rejected():

    data = make_data().iloc[0:0]

    with pytest.raises(ValueError):

        run_detector_by_service(
            detect_median_mad,
            data
        )


def test_missing_service_rejected():

    data = make_data().drop(
        columns=["service"]
    )

    with pytest.raises(ValueError):

        run_detector_by_service(
            detect_median_mad,
            data
        )


def test_no_false_alert_from_other_service():

    data = make_data()

    result = run_detector_by_service(
        detect_median_mad,
        data,
        history_size=20,
        min_samples=10,
        threshold=3.5
    )

    assert result["is_anomaly"].sum() == 0