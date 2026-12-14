import pandas as pd

EDGE_KEYS = ["service", "caller", "callee"]

WINDOW_KEYS = EDGE_KEYS + ["window_start_ms"]


def run_detector_by_service(detector, data, **kwargs):
    missing = [
        col for col in WINDOW_KEYS
        if col not in data.columns
    ]

    if missing:
        raise ValueError(
            f"Missing required columns: {missing}"
        )

    if data.empty:
        raise ValueError("Input dataset is empty")

    if data[WINDOW_KEYS].isna().any().any():
        raise ValueError("Missing edge-window keys")

    if data.duplicated(WINDOW_KEYS).any():
        raise ValueError("Duplicate edge-window keys")

    outputs = []

    for service_id, group in data.groupby(
        "service",
        sort=False
    ):
        result = detector(
            group.copy(),
            **kwargs
        )

        result["service"] = service_id

        outputs.append(result)

    output = pd.concat(
        outputs,
        ignore_index=True
    )

    if len(output) != len(data):
        raise ValueError("Unexpected output length")

    if output.duplicated(WINDOW_KEYS).any():
        raise ValueError("Duplicate output keys")

    original_keys = data[WINDOW_KEYS].sort_values(
        WINDOW_KEYS
    ).reset_index(drop=True)

    output_keys = output[WINDOW_KEYS].sort_values(
        WINDOW_KEYS
    ).reset_index(drop=True)

    pd.testing.assert_frame_equal(
        original_keys,
        output_keys
    )

    return output.sort_values(
        WINDOW_KEYS
    ).reset_index(drop=True)