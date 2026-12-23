"""Read-only analysis of the final, locked research outputs."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
METHODS = {"LightGBM_C": "LightGBM – Set C", "Mean3": "Three-week mean", "Persistence": "Persistence"}
PRED = "LightGBM_C"
ALERT = PRED + "_Alert"
RDHS = tuple(sorted(["Ampara","Anuradhapura","Badulla","Batticaloa","Colombo","Galle","Gampaha","Hambantota","Jaffna","Kalmunai","Kalutara","Kandy","Kegalle","Kilinochchi","Kurunegala","Mannar","Matale","Matara","Moneragala","Mullaitivu","Nuwara Eliya","Polonnaruwa","Puttalam","Ratnapura","Trincomalee","Vavuniya"]))

def require(test, msg):
    if not bool(test):
        raise ValueError(msg)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def verify_reference(history, thresholds):
    """Independent reproduction for verification only; never replace locked thresholds."""
    ref = history[history.Week_End.dt.year.between(2019, 2023)].copy()
    require(len(ref) == 6786, "Wrong reference record count")
    ref["Target_Month"] = ref.Week_End.dt.month
    stats = ref.groupby(["District", "Target_Month"]).Observed_Cases.agg(
        Reference_Records="size", Historical_Mean="mean", Historical_SD="std").reset_index()
    match = thresholds.merge(stats, on=["District","Target_Month"], suffixes=("_locked","_computed"), validate="one_to_one")
    require(len(match)==312, "Missing historical climatology groups")
    for col in ["Reference_Records","Historical_Mean","Historical_SD"]:
        require(np.allclose(match[col+"_locked"],match[col+"_computed"],rtol=0,atol=1e-10), f"Reference {col} differs from lock")
    require(np.allclose(thresholds.Threshold,thresholds.Historical_Mean+2*thresholds.Historical_SD,rtol=0,atol=1e-10),"Threshold formula mismatch")

def metrics(data):
    output=[]
    for model,label in METHODS.items():
        e=data[model]-data.Actual
        a=data.Actual_Alert.astype(bool); p=data[model+"_Alert"].astype(bool)
        tp=int((a&p).sum()); tn=int((~a&~p).sum()); fp=int((~a&p).sum()); fn=int((a&~p).sum())
        divide=lambda x,y: x/y if y else np.nan
        output.append(dict(Model=model,N=len(data),MAE=e.abs().mean(),RMSE=np.sqrt((e**2).mean()),Bias=e.mean(),
            Negative_Predictions=int((data[model]<0).sum()),Actual_Alerts=int(a.sum()),Predicted_Alerts=int(p.sum()),
            TP=tp,TN=tn,FP=fp,FN=fn,Precision=divide(tp,tp+fp),Recall=divide(tp,tp+fn),
            F1_Score=divide(2*tp,2*tp+fp+fn),Specificity=divide(tn,tn+fp),Accuracy=divide(tp+tn,len(data))))
    return pd.DataFrame(output)

def load_data(folder=ROOT/"data"):
    folder=Path(folder)
    manifest=read_json(folder/"Dashboard_Data_Manifest.json")
    for fn,digest in manifest["files"].items():
        require(sha(folder/fn)==digest,f"File integrity check failed: {fn}")
    pred_lock=read_json(folder/"Unseen_Prediction_Lock.json")
    th_lock=read_json(folder/"Outbreak_Threshold_Lock.json")
    alert_lock=read_json(folder/"Unseen_Alert_Lock.json")
    receipt=read_json(folder/"Unseen_Target_Access_Receipt.json")
    require(sha(folder/"Final_Configuration_Lock.json")==pred_lock["configuration_lock_sha256"],"Configuration lock mismatch")
    for lock,name,key in [(pred_lock,"Unseen_Predictions_LOCKED.csv","prediction_sha256"),
                          (th_lock,"Outbreak_Thresholds_LOCKED.csv","threshold_sha256"),
                          (alert_lock,"Unseen_Predictions_and_Alerts_LOCKED.csv","alert_sha256")]:
        require(sha(folder/name)==lock[key],f"Research lock mismatch: {name}")
        require(receipt[key]==lock[key],f"Evaluation access receipt mismatch: {name}")
        require(not lock["protected_targets_accessed"], "Lock must precede protected target access")
    require(receipt["protected_targets_accessed"],"Final evaluation receipt missing")
    require(th_lock["method"]=="Historical Mean + 2 SD" and th_lock["reference_years"]==list(range(2019,2024))
            and th_lock["comparison_operator"]==">" and th_lock["grouping"]=="RDHS and reporting week-end month","Wrong threshold methodology")
    require(pred_lock["prediction_policy"]=="raw","Wrong prediction policy")
    raw=pd.read_csv(folder/"Unseen_Predictions_LOCKED.csv")
    alerts=pd.read_csv(folder/"Unseen_Predictions_and_Alerts_LOCKED.csv")
    data=pd.read_csv(folder/"Unseen_Evaluation_Data.csv")
    t=pd.read_csv(folder/"Outbreak_Thresholds_LOCKED.csv")
    history=pd.read_csv(folder/"Development_History.csv",parse_dates=["Week_Start","Week_End"])
    require(len(history)==11726 and history.Week_End.max()==pd.Timestamp("2024-12-06"),"Historical cutoff mismatch")
    require(not history.duplicated(["District","Week_End"]).any(),"Duplicate history")
    require(set(history.District)==set(RDHS),"Historical RDHS coverage mismatch")
    require(len(raw)==len(alerts)==len(data)==1898 and not data.Record_ID.duplicated().any(),"Unexpected prediction records")
    require(set(data.District)==set(RDHS),"RDHS coverage mismatch")
    require(data.Test_Year.value_counts().to_dict()=={2025:1352,2026:546},"Reporting year counts mismatch")
    require(data.Horizon_Days.value_counts().to_dict()=={28:1794,30:104},"Forecast horizon counts mismatch")
    pd.testing.assert_frame_equal(raw,alerts[raw.columns])
    pd.testing.assert_frame_equal(alerts,data[alerts.columns])
    for c in ["Week_Start","Week_End","Target_Week_Start","Target_Week_End"]:
        data[c]=pd.to_datetime(data[c],format="%Y-%m-%d",errors="raise")
    require(data.groupby("Target_Week_Start").District.nunique().eq(26).all(),"Incomplete weekly coverage")
    require(not data.duplicated(["District","Target_Week_Start"]).any(),"Duplicate regional forecast")
    require((data.Target_Week_Start-data.Week_Start).dt.days.eq(data.Horizon_Days).all(),"Stored horizon mismatch")
    require(data.Target_Week_Start.dt.year.eq(data.Test_Year).all(),"Reporting year mismatch")
    require(data.Target_Week_End.dt.month.eq(data.Target_Month).all(),"Threshold month mismatch")
    require(len(t)==312 and not t.duplicated(["District","Target_Month"]).any() and set(t.District)==set(RDHS),"Incomplete threshold table")
    require(t.Reference_Records.sum()==6786 and t.Target_Month.between(1,12).all(),"Invalid threshold groups")
    verify_reference(history,t)
    joined=data.merge(t[["District","Target_Month","Threshold","Reference_Records"]],on=["District","Target_Month"],suffixes=("","_locked"),validate="many_to_one")
    require(len(joined)==1898 and np.allclose(joined.Threshold,joined.Threshold_locked,rtol=0,atol=1e-10),"Alert threshold join mismatch")
    for c in [*METHODS,"Actual"]:
        require(np.isfinite(data[c]).all(),"Invalid case values")
        require((joined[c]>joined.Threshold_locked).astype(int).eq(joined[c+"_Alert"]).all(),f"Alert classification mismatch: {c}")
    data=joined.drop(columns="Threshold_locked").sort_values(["Target_Week_Start","District"]).reset_index(drop=True)
    saved=pd.read_csv(folder/"Final_Unseen_Evaluation_Summary.csv").set_index("Model")
    calc=metrics(data).set_index("Model")
    for c in saved.columns:
        require(np.allclose(calc.loc[saved.index,c],saved[c],rtol=0,atol=1e-10),f"Saved evaluation mismatch: {c}")
    ci=pd.read_csv(folder/"Unseen_Block_Bootstrap_Paired_Comparisons.csv")
    return data,t,history,ci
