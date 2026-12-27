
import numpy as np
import pandas as pd

from sklearn.ensemble import IsolationForest


def detect_isolation_forest(
    df,
    train_end,
    features=None,
    min_samples=20,
    n_estimators=100,
    random_state=42,
    threshold=None
):
    if features is None:
        features = ["latency_median"]

    df = df.copy()

    df["window_start"] = pd.to_datetime(
        df["window_start"]
    )

    train_end = pd.Timestamp(train_end)

    df = df.sort_values(
        ["caller", "callee", "window_start"]
    ).reset_index(drop=True)

    df["anomaly_score"] = np.nan

    df["is_anomaly"] = pd.Series(
        pd.NA,
        index=df.index,
        dtype="boolean"
    )

    groups = df.groupby(["caller", "callee"])

    for (caller, callee), group in groups:

        # Chỉ dùng dữ liệu trước train_end
        train = group[
            group["window_start"] < train_end
        ].dropna(subset=features)

        # Không đủ dữ liệu để fit
        if len(train) < min_samples:
            continue

        X_train = train[features]

        model = IsolationForest(
            n_estimators=n_estimators,
            contamination="auto",
            random_state=random_state
        )

        model.fit(X_train)

        # Chỉ chấm điểm dữ liệu sau train
        target = group[
            group["window_start"] >= train_end
        ].dropna(subset=features)

        if target.empty:
            continue

        X_target = target[features]

        # Đảo dấu: điểm càng cao càng bất thường
        scores = -model.score_samples(X_target)

        if threshold is None:
            predictions = model.predict(X_target) == -1
        else:
            predictions = scores > threshold

        df.loc[
            target.index,
            "anomaly_score"
        ] = scores

        df.loc[
            target.index,
            "is_anomaly"
        ] = predictions

    return df
