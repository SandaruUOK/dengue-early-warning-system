def prepare_sarimax_inputs(
    train_df,
    val_df,
    paths,
    district,
    set_name
):

    # Regional identity is retained through model assignment
    model_features = [
        col for col in feature_lists[set_name]
        if col not in regional_cols
    ]

    train = (
        train_df[train_df["District"].eq(district)]
        .sort_values("Week_Start")
        .reset_index(drop=True)
    )

    val = (
        val_df[val_df["District"].eq(district)]
        .sort_values("Week_Start")
        .reset_index(drop=True)
    )

    path = (
        paths[paths["District"].eq(district)]
        .sort_values(["Week_Start", "Forecast_Step"])
        .reset_index(drop=True)
    )

    # Verify constant regional indicators
    assert train[regional_cols].nunique().eq(1).all()
    assert val[regional_cols].nunique().eq(1).all()

    assert np.array_equal(
        train[regional_cols].iloc[0].to_numpy(),
        val[regional_cols].iloc[0].to_numpy()
    )

    train_index = pd.DatetimeIndex(
        train["Target_Week_Start"],
        freq="7D"
    )

    validation_origins = pd.DatetimeIndex(
        val["Week_Start"],
        freq="7D"
    )

    train_y = pd.Series(
        train[target_col].to_numpy(dtype=float),
        index=train_index,
        name="Dengue_Cases"
    )

    train_x = train[
        model_features
    ].to_numpy(dtype=float)

    # Five periods: current state update + four forecasts
    assert len(path) == len(val) * 5

    assert np.array_equal(
        path["Record_ID"].to_numpy(),
        np.repeat(val["Record_ID"].to_numpy(), 5)
    )

    assert np.array_equal(
        path["Forecast_Step"].to_numpy(),
        np.tile(np.arange(5), len(val))
    )

    path_x = path[
        model_features
    ].to_numpy(dtype=float).reshape(
        len(val), 5, len(model_features)
    )

    # Verify consistent predictors for overlapping target dates
    assert np.allclose(
        path_x[:-1, 1:, :],
        path_x[1:, :-1, :],
        atol=1e-8,
        rtol=0
    )

    assert (
        train_index[-1] + pd.Timedelta(days=7)
        == validation_origins[0]
    )

    assert np.isfinite(train_x).all()
    assert np.isfinite(path_x).all()
    assert np.isfinite(train_y).all()

    return {
        "district": district,
        "set_name": set_name,
        "feature_names": model_features,
        "train_y": train_y,
        "train_x": train_x,

        "validation_origins": validation_origins,

        # Actual cases available at each forecast origin
        "observed_y": val["cases_lag4"].to_numpy(dtype=float),

        "update_x": path_x[:, 0, :],
        "future_x": path_x[:, 1:, :],

        "truth": val[
            metadata_cols
            + [
                target_col,
                "cases_lag4",
                "cases_lag5",
                "cases_lag6"
            ]
        ].copy()
    }


def transform_exog(
    values,
    index,
    scaler,
    feature_names,
    include_intercept
):

    transformed = pd.DataFrame(
        scaler.transform(values),
        columns=feature_names,
        index=index
    )

    if include_intercept:
        transformed.insert(0, "Intercept", 1.0)

    return transformed


def fit_sarimax_model(
    data,
    order=(1, 0, 0),
    seasonal_order=(0, 0, 0, 0),
    maxiter=200
):

    start_time = time.perf_counter()

    scaler = StandardScaler()

    scaler.fit(data["train_x"])

    # Avoid an unidentified constant in differenced models
    include_intercept = (
        order[1] == 0
        and seasonal_order[1] == 0
    )

    train_x = transform_exog(
        data["train_x"],
        data["train_y"].index,
        scaler,
        data["feature_names"],
        include_intercept
    )

    matrix_rank = np.linalg.matrix_rank(
        train_x.to_numpy()
    )

    assert matrix_rank == train_x.shape[1], (
        "Rank-deficient SARIMAX design matrix."
    )

    with warnings.catch_warnings(record=True) as captured:

        warnings.simplefilter("always")

        model = SARIMAX(
            data["train_y"],
            exog=train_x,
            order=order,
            seasonal_order=seasonal_order,
            trend="n",
            enforce_stationarity=True,
            enforce_invertibility=True
        )

        fitted = model.fit(
            disp=False,
            maxiter=maxiter
        )

    return {
        "model": fitted,
        "scaler": scaler,
        "feature_names": data["feature_names"],
        "include_intercept": include_intercept,
        "order": order,
        "seasonal_order": seasonal_order,
        "matrix_rank": matrix_rank,
        "design_columns": train_x.shape[1],
        "converged": bool(
            fitted.mle_retvals.get("converged", False)
        ),

        "warnings": [
            str(w.message)
            for w in captured
        ],

        "training_seconds":
            time.perf_counter() - start_time
    }


def rolling_four_step_forecast(data, fit_result):

    assert fit_result["converged"]

    state = fit_result["model"]
    scaler = fit_result["scaler"]

    initial_params = np.asarray(
        state.params
    ).copy()

    records = []

    for i, origin in enumerate(
        data["validation_origins"]
    ):

        previous_date = state.model.data.row_labels[-1]

        assert (
            previous_date + pd.Timedelta(days=7)
            == origin
        )

        current_index = pd.date_range(
            origin,
            periods=1,
            freq="7D"
        )

        current_y = pd.Series(
            [data["observed_y"][i]],
            index=current_index,
            name="Dengue_Cases"
        )

        current_x = transform_exog(
            data["update_x"][i:i+1],
            current_index,
            scaler,
            fit_result["feature_names"],
            fit_result["include_intercept"]
        )

        # Update state without re-estimating model parameters
        state = state.extend(
            endog=current_y,
            exog=current_x
        )

        unchanged = np.array_equal(
            initial_params,
            np.asarray(state.params)
        )

        assert unchanged

        future_index = pd.date_range(
            origin + pd.Timedelta(weeks=1),
            periods=4,
            freq="7D"
        )

        future_x = transform_exog(
            data["future_x"][i],
            future_index,
            scaler,
            fit_result["feature_names"],
            fit_result["include_intercept"]
        )

        predicted = state.get_forecast(
            steps=4,
            exog=future_x
        ).predicted_mean

        assert predicted.index.equals(future_index)
        assert np.isfinite(predicted).all()

        records.append({
            "Week_Start": origin,
            "Target_Week_Start": future_index[-1],

            "Prediction_t1": predicted.iloc[0],
            "Prediction_t2": predicted.iloc[1],
            "Prediction_t3": predicted.iloc[2],
            "Predicted": predicted.iloc[3],

            "Parameters_Unchanged": unchanged
        })

    predictions = pd.DataFrame(records)

    truth = data["truth"].reset_index(drop=True)

    assert predictions["Target_Week_Start"].equals(
        truth["Target_Week_Start"]
    )

    predictions["Record_ID"] = truth["Record_ID"]
    predictions["District"] = truth["District"]
    predictions["Actual"] = truth[target_col]

    predictions["Persistence"] = truth["cases_lag4"]

    predictions["Recent_3_Week_Mean"] = truth[
        ["cases_lag4", "cases_lag5", "cases_lag6"]
    ].mean(axis=1)

    return predictions


def scale_sarimax_data(data, target_scale):

    scaled_data = data.copy()

    scaled_data["train_y"] = (
        data["train_y"] / target_scale
    )

    scaled_data["observed_y"] = (
        data["observed_y"] / target_scale
    )

    return scaled_data


def fit_scaled_sarimax(
    data,
    order=(1, 0, 0),
    seasonal_order=(0, 0, 0, 0),
    maxiter=200
):

    # Calculate scale using training targets only
    target_scale = max(
        float(data["train_y"].std(ddof=0)),
        1.0
    )

    assert np.isfinite(target_scale)

    scaled_data = scale_sarimax_data(
        data,
        target_scale
    )

    fit_result = fit_sarimax_model(
        scaled_data,
        order=order,
        seasonal_order=seasonal_order,
        maxiter=maxiter
    )

    fit_result["target_scale"] = target_scale

    return fit_result


def forecast_scaled_sarimax(data, fit_result):

    target_scale = fit_result["target_scale"]

    scaled_data = scale_sarimax_data(
        data,
        target_scale
    )

    predictions = rolling_four_step_forecast(
        scaled_data,
        fit_result
    )

    prediction_columns = [
        "Prediction_t1",
        "Prediction_t2",
        "Prediction_t3",
        "Predicted"
    ]

    # Restore predictions to original dengue case scale
    predictions[prediction_columns] *= target_scale

    assert np.isfinite(
        predictions[prediction_columns].to_numpy()
    ).all()

    # Verify that actual dengue counts remain unchanged
    assert np.array_equal(
        predictions["Actual"].to_numpy(),
        data["truth"][target_col].to_numpy()
    )

    return predictions


def reconstruct_history(train, val):

    columns = [
        "District",
        "Week_Start"
    ] + history_feature_cols

    source = pd.concat(
        [train[columns], val[columns]],
        ignore_index=True
    )

    parts = []

    for variable, lag_features in observation_features.items():

        for lag, col in lag_features.items():

            parts.append(pd.DataFrame({
                "District": source["District"],
                "Variable": variable,

                "Observation_Week":
                    source["Week_Start"]
                    - pd.Timedelta(weeks=lag - 4),

                "Value": source[col].astype(float),
                "Available_From": source["Week_Start"]
            }))

    # Only training labels are included
    parts.append(pd.DataFrame({
        "District": train["District"],
        "Variable": "Cases",
        "Observation_Week": train["Target_Week_Start"],
        "Value": train[target_col].astype(float),
        "Available_From": train["Target_Week_Start"]
    }))

    history = (
        pd.concat(parts, ignore_index=True)
        .groupby(
            ["District", "Variable", "Observation_Week"]
        )
        .agg(
            Value=("Value", "first"),
            Minimum_Value=("Value", "min"),
            Maximum_Value=("Value", "max"),
            Available_From=("Available_From", "min")
        )
    )

    difference = (
        history["Maximum_Value"]
        - history["Minimum_Value"]
    )

    assert difference.le(1e-8).all()

    return history[["Value", "Available_From"]]


def build_forecast_path(val, history, climatology):

    origins = val[
        ["Record_ID", "District", "Zone", "Week_Start"]
    ].copy()

    paths = pd.concat(
        [
            origins.assign(
                Forecast_Step=h,

                Required_Week=(
                    origins["Week_Start"]
                    + pd.Timedelta(weeks=h)
                )
            )
            for h in range(5)
        ],
        ignore_index=True
    )

    # Reconstruct lag predictors
    for variable, lag_features in observation_features.items():

        for lag, col in lag_features.items():

            source_week = (
                paths["Required_Week"]
                - pd.Timedelta(weeks=lag)
            )

            lookup = pd.MultiIndex.from_arrays(
                [
                    paths["District"],
                    np.repeat(variable, len(paths)),
                    source_week
                ],
                names=[
                    "District",
                    "Variable",
                    "Observation_Week"
                ]
            )

            matched = history.reindex(
                lookup
            ).reset_index(drop=True)

            assert matched["Value"].notna().all()

            assert (
                source_week <= paths["Week_Start"]
            ).all()

            assert (
                matched["Available_From"]
                <= paths["Week_Start"]
            ).all()

            paths[col] = matched["Value"].to_numpy()

    # Seasonal features
    days_in_year = np.where(
        paths["Required_Week"].dt.is_leap_year,
        366,
        365
    )

    angle = (
        2 * np.pi
        * (paths["Required_Week"].dt.dayofyear - 1)
        / days_in_year
    )

    paths["week_sin"] = np.sin(angle)
    paths["week_cos"] = np.cos(angle)

    # Original regional features
    for col in rdhs_cols:

        paths[col] = paths["District"].eq(
            col.removeprefix("rdhs_")
        ).astype(int)

    for col in zone_cols:

        paths[col] = paths["Zone"].eq(
            col.removeprefix("zone_")
        ).astype(int)

    # Fold-specific rainfall anomalies
    for lag in [8, 9, 10]:

        source_end = (
            paths["Required_Week"]
            - pd.Timedelta(weeks=lag)
            + pd.Timedelta(days=6)
        )

        lookup = pd.MultiIndex.from_arrays(
            [
                paths["District"],
                source_end.dt.month.astype("int64")
            ],
            names=["District", "Calendar_Month"]
        )

        monthly_mean = climatology.reindex(
            lookup
        ).to_numpy()

        assert np.isfinite(monthly_mean).all()

        paths[f"rain_anom_lag{lag}"] = (
            paths[f"rain_lag{lag}"].to_numpy()
            - monthly_mean
        )

    return paths


def calculate_metrics(actual, predicted):

    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)

    error = predicted - actual

    return {
        "MAE": np.mean(np.abs(error)),
        "RMSE": np.sqrt(np.mean(error ** 2)),
        "Bias": np.mean(error),

        "Negative_Predictions":
            int(np.sum(predicted < 0)),

        "Records": len(actual)
    }
