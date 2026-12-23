def run_regional_trial(
    ref_outer,
    inner_year,
    set_name,
    candidate,
    district
):

    start_time = time.perf_counter()

    data = prepare_sarimax_inputs(
        inner_datasets[set_name][ref_outer][inner_year]["train"],
        inner_datasets[set_name][ref_outer][inner_year]["validation"],
        inner_forecast_paths[ref_outer][inner_year],
        district,
        set_name
    )

    result = {
        "District": district,
        "Candidate_ID": candidate["Candidate_ID"],
        "Training_Rows": len(data["train_y"]),
        "Attempts": 0,
        "Status": "FAILED",
        "Warnings": [],
        "Error": "",
        "Metrics": None,
        "Predictions": None,
        "Target_Scale": None,
        "Total_Seconds": None
    }

    iteration_limits = [
        TUNING_CONFIG["Initial_Maxiter"],
        TUNING_CONFIG["Retry_Maxiter"]
    ]

    with threadpool_limits(limits=1):

        for maxiter in iteration_limits:

            result["Attempts"] += 1

            try:

                fitted = fit_scaled_sarimax(
                    data,
                    order=candidate["Order"],
                    seasonal_order=candidate["Seasonal_Order"],
                    maxiter=maxiter
                )

            except (
                np.linalg.LinAlgError,
                FloatingPointError
            ) as error:

                result["Error"] = str(error)

                continue

            result["Warnings"].extend(
                fitted["warnings"]
            )

            finite = (
                np.isfinite(
                    fitted["model"].params
                ).all()
                and np.isfinite(
                    fitted["model"].llf
                )
            )

            if not fitted["converged"] or not finite:

                result["Error"] = (
                    "Non-convergence or non-finite parameters."
                )

                continue

            predictions = forecast_scaled_sarimax(
                data,
                fitted
            )

            assert len(predictions) == len(
                data["validation_origins"]
            )

            assert predictions[
                "Parameters_Unchanged"
            ].all()

            assert (
                predictions["Target_Week_Start"]
                - predictions["Week_Start"]
            ).dt.days.eq(28).all()

            result["Metrics"] = calculate_metrics(
                predictions["Actual"],
                predictions["Predicted"]
            )

            result["Target_Scale"] = (
                fitted["target_scale"]
            )

            result["Predictions"] = predictions

            result["Status"] = "PASS"
            result["Error"] = ""

            break

    result["Total_Seconds"] = (
        time.perf_counter() - start_time
    )

    return result


def summarize_candidate(payload, expected_ids):

    region_results = payload["Regions"]

    passed = [
        result for result in region_results.values()
        if result["Status"] == "PASS"
    ]

    failed = [
        result for result in region_results.values()
        if result["Status"] != "PASS"
    ]

    missing_districts = [
        d for d in districts
        if d not in region_results
    ]

    metrics = None

    if failed:

        status = "INELIGIBLE"

    elif missing_districts:

        status = "IN_PROGRESS"

    else:

        status = "COMPLETE"

        predictions = pd.concat(
            [r["Predictions"] for r in passed],
            ignore_index=True
        )

        assert not predictions["Record_ID"].duplicated().any()

        assert (
            set(predictions["Record_ID"])
            == set(expected_ids)
        )

        assert len(predictions) == len(expected_ids)

        metrics = {
            key: float(value)
            for key, value in calculate_metrics(
                predictions["Actual"],
                predictions["Predicted"]
            ).items()
        }

    return {
        "Status": status,
        "Attempted_RDHS": len(region_results),
        "Passed_RDHS": len(passed),
        "Failed_RDHS": len(failed),
        "Not_Attempted_RDHS": missing_districts,
        "Expected_Records": len(expected_ids),
        "Prediction_Records": sum(
            len(r["Predictions"])
            for r in passed
        ),
        "Total_Seconds": float(sum(
            r["Total_Seconds"]
            for r in region_results.values()
        )),
        "Metrics": metrics
    }


def log_inner_candidate(
    ref_outer,
    inner_year,
    set_name,
    candidate,
    summary,
    checkpoint_path
):

    candidate_id = candidate["Candidate_ID"]

    tracking_key = (
        f"{ref_outer}_{inner_year}_"
        f"{set_name}_{candidate_id}_"
        f"{ENGINE_HASH[:12]}"
    )

    existing = client.search_runs(
        experiment_ids=[experiment_id],
        filter_string=(
            "tags.run_kind = 'inner_candidate' and "
            f"tags.tracking_key = '{tracking_key}' and "
            "attributes.status = 'FINISHED'"
        )
    )

    if existing:

        backup_mlflow_database()

        return existing[0].info.run_id

    with mlflow.start_run(
        experiment_id=experiment_id,
        run_name=f"Inner_{inner_year}_{set_name}_{candidate_id}"
    ) as run:

        mlflow.set_tags({
            "run_kind": "inner_candidate",
            "tracking_key": tracking_key,
            "candidate_status": summary["Status"],
            "config_hash": config_hash,
            "engine_hash": ENGINE_HASH
        })

        mlflow.log_params({
            "Reference_Outer": ref_outer,
            "Inner_Year": inner_year,
            "Feature_Set": set_name,
            "Candidate_ID": candidate_id,
            "Order": str(candidate["Order"]),
            "Seasonal_Order": str(candidate["Seasonal_Order"]),
            "Checkpoint": str(
                checkpoint_path.relative_to(RUN_DIR)
            )
        })

        mlflow.log_metrics({
            "attempted_rdhs": summary["Attempted_RDHS"],
            "passed_rdhs": summary["Passed_RDHS"],
            "failed_rdhs": summary["Failed_RDHS"],
            "prediction_records": summary["Prediction_Records"],
            "runtime_seconds": summary["Total_Seconds"]
        })

        if summary["Metrics"] is not None:

            mlflow.log_metrics(
                summary["Metrics"]
            )

        mlflow.log_dict(
            summary,
            "candidate_summary.json"
        )

        run_id = run.info.run_id

    backup_mlflow_database()

    return run_id


def run_inner_candidate(
    ref_outer,
    inner_year,
    set_name,
    candidate,
    max_new_regions=None
):

    assert (
        cache_context_map[(ref_outer, inner_year)]
        == (ref_outer, inner_year)
    )

    candidate_id = candidate["Candidate_ID"]

    checkpoint_path = (
        INNER_CHECKPOINT_DIR
        / f"Ref_{ref_outer}_Inner_{inner_year}"
        / f"Set_{set_name}"
        / f"{candidate_id}.joblib"
    )

    experiment_key = {
        "Reference_Outer": ref_outer,
        "Inner_Year": inner_year,
        "Feature_Set": set_name,
        "Candidate_ID": candidate_id,
        "Engine_SHA256": ENGINE_HASH
    }

    payload = load_checkpoint(
        checkpoint_path,
        experiment_key
    )

    if payload is None:

        payload = {
            "Regions": {}
        }

    expected_ids = inner_datasets[
        set_name
    ][ref_outer][inner_year]["validation"][
        "Record_ID"
    ].tolist()

    newly_trained = 0

    summary = summarize_candidate(
        payload,
        expected_ids
    )

    for district in districts:

        if summary["Status"] != "IN_PROGRESS":
            break

        if district in payload["Regions"]:
            continue

        if (
            max_new_regions is not None
            and newly_trained >= max_new_regions
        ):
            break

        regional_result = run_regional_trial(
            ref_outer,
            inner_year,
            set_name,
            candidate,
            district
        )

        payload["Regions"][district] = regional_result

        newly_trained += 1

        summary = summarize_candidate(
            payload,
            expected_ids
        )

        payload["Summary"] = summary

        save_checkpoint(
            checkpoint_path,
            experiment_key,
            payload
        )

        print(
            f'{district}: {regional_result["Status"]} | '
            f'{summary["Attempted_RDHS"]}/26 saved',
            flush=True
        )

    if summary["Status"] in [
        "COMPLETE",
        "INELIGIBLE"
    ]:

        run_id = log_inner_candidate(
            ref_outer,
            inner_year,
            set_name,
            candidate,
            summary,
            checkpoint_path
        )

        payload["Summary"] = summary
        payload["MLflow_Run_ID"] = run_id

        save_checkpoint(
            checkpoint_path,
            experiment_key,
            payload
        )

    return {
        "Summary": summary,
        "Newly_Trained": newly_trained,
        "Checkpoint_Path": str(checkpoint_path)
    }
