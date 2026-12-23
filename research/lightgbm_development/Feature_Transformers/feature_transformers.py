"""Leakage-safe, reusable sklearn-style feature transformers for the dengue A-D sets.

All seasonal, categorical, and climatology transformers are fitted on the
current training fold. The lag transformer is stateless: supply chronological
observations available through each split's latest input week, including warmup
history. It uses only current/past observations within each RDHS per row.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin, clone
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.utils.validation import check_is_fitted

TARGET = 'Target_Cases_t_plus_4'
METADATA = ['Record_ID', 'District', 'Zone', 'Month', 'Week_Start', 'Week_End', 'Target_Week_Start']
DATE_COLUMNS = ['Week_Start', 'Week_End', 'Target_Week_Start']
WEATHER = {'rain': 'Total_Rainfall_mm', 'temp': 'Avg_Temp_C', 'humidity': 'Avg_Humidity_pct'}
ANOMALY_LAGS = (8, 9, 10)
FOLD_COUNTS = {2021:(6396,1248), 2022:(7748,1274), 2023:(9126,1248), 2024:(10478,1144)}
FINALIZATION_CUTOFF = pd.Timestamp('2024-12-06')
GEO_FEATURES = ['Latitude', 'Longitude']
RDHS_COORDINATES = {
    'Colombo': (6.9271,79.8612), 'Gampaha': (7.0873,80.0144), 'Kalutara': (6.5854,80.2108),
    'Kandy': (7.2906,80.6337), 'Matale': (7.4675,80.6234), 'Nuwara Eliya': (6.9497,80.7891),
    'Galle': (6.0535,80.2210), 'Hambantota': (6.1429,81.1212), 'Matara': (5.9549,80.5550),
    'Jaffna': (9.6615,80.0255), 'Kilinochchi': (9.3803,80.3770), 'Mannar': (8.9810,79.9044),
    'Vavuniya': (8.7514,80.4971), 'Mullaitivu': (9.2671,80.8128), 'Batticaloa': (7.7170,81.6924),
    'Ampara': (7.2911,81.6724), 'Trincomalee': (8.5922,81.1996), 'Kurunegala': (7.4867,80.3647),
    'Puttalam': (8.0362,79.8283), 'Anuradhapura': (8.3114,80.4037), 'Polonnaruwa': (7.9403,81.0188),
    'Badulla': (6.9934,81.0550), 'Moneragala': (6.8728,81.3507), 'Ratnapura': (6.6828,80.3992),
    'Kegalle': (7.2513,80.3464), 'Kalmunai': (7.4144,81.8306)
}



def _require(X, cols):
    if not isinstance(X, pd.DataFrame):
        raise TypeError('Pass a pandas DataFrame with named columns.')
    missing = set(cols) - set(X.columns)
    if missing:
        raise ValueError(f'Missing columns: {sorted(missing)}')
    if not X.columns.is_unique:
        raise ValueError('Duplicate column names.')


def _dates(series):
    out = pd.to_datetime(series, errors='raise', format='ISO8601')
    if out.isna().any():
        raise ValueError('Missing dates.')
    return out


def _finite(X, columns):
    if not np.isfinite(X[list(columns)].to_numpy(dtype=float)).all():
        raise ValueError(f'Missing/nonfinite historical values: {list(columns)}')


class ReportingLagTransformer(TransformerMixin, BaseEstimator):
    """Target-relative lags for a four-reporting-week direct forecast.

    Input is the original history (one row/RDHS/reporting week), not isolated
    validation rows. Include preceding observed history, including any warmup
    or fold-boundary weeks. Output retains input rows/order. Initial unavailable
    lags remain NaN rather than being fabricated; selection of the existing
    eligible evaluation records happens afterwards. No target values are read.
    """
    def fit(self, X, y=None):
        _require(X, ['District', 'Week_Start', 'Week_End', 'Dengue Cases', *WEATHER.values()])
        self.is_fitted_ = True
        return self

    def transform(self, X):
        check_is_fitted(self, 'is_fitted_')
        _require(X, ['District', 'Week_Start', 'Week_End', 'Dengue Cases', *WEATHER.values()])
        out = X.copy()
        out['Week_Start'] = _dates(out['Week_Start'])
        out['Week_End'] = _dates(out['Week_End'])
        if out['District'].isna().any() or out.duplicated(['District','Week_Start']).any():
            raise ValueError('Missing RDHS or duplicate reporting week.')
        if '_lag_original_position' in out:
            raise ValueError('Reserved column name already present.')
        out['_lag_original_position'] = np.arange(len(out))
        out = out.sort_values(['District','Week_Start']).reset_index(drop=True)
        _finite(out, ['Dengue Cases', *WEATHER.values()])
        groups = out.groupby('District', sort=False)
        # A chronological shift retains the actual reporting calendar, including
        # the intentional 2025/2026 calendar change (no fixed-day subtraction).
        for lag in range(4, 7):
            out[f'cases_lag{lag}'] = groups['Dengue Cases'].shift(lag-4)
        for prefix, source in WEATHER.items():
            for lag in range(4,13):
                out[f'{prefix}_lag{lag}'] = groups[source].shift(lag-4)
        for lag in ANOMALY_LAGS:
            out[f'rain_source_month_lag{lag}'] = groups['Week_End'].shift(lag-4).dt.month
        out = out.sort_values('_lag_original_position').drop(columns='_lag_original_position')
        out.index = X.index
        return out


class TargetSeasonalityTransformer(TransformerMixin, BaseEstimator):
    """Deterministic annual cycle based on the known target reporting date."""
    def fit(self, X, y=None):
        _require(X, ['Target_Week_Start'])
        self.is_fitted_ = True
        return self

    def transform(self, X):
        check_is_fitted(self, 'is_fitted_')
        _require(X, ['Target_Week_Start'])
        out = X.copy()
        dates = _dates(out['Target_Week_Start'])
        angle = 2*np.pi*(dates.dt.dayofyear-1)/np.where(dates.dt.is_leap_year,366,365)
        out['week_sin'], out['week_cos'] = np.sin(angle), np.cos(angle)
        return out


class RegionalOneHotTransformer(TransformerMixin, BaseEstimator):
    """Learn RDHS and climatic-zone categories from the training fold only."""
    def fit(self, X, y=None):
        _require(X, ['District','Zone'])
        if X[['District','Zone']].isna().any().any():
            raise ValueError('Missing RDHS or climatic zone.')
        self.encoder_ = OneHotEncoder(handle_unknown='error', sparse_output=False, dtype=np.int8)
        self.encoder_.fit(X[['District','Zone']])
        self.feature_names_ = [f'{p}_{v}' for p, cats in zip(('rdhs','zone'),self.encoder_.categories_) for v in cats]
        return self

    def transform(self, X):
        check_is_fitted(self, 'encoder_')
        _require(X, ['District','Zone'])
        out = X.copy()
        encoded = self.encoder_.transform(X[['District','Zone']])
        for name, values in zip(self.feature_names_,encoded.T):
            out[name] = values
        return out


class RainfallAnomalyTransformer(TransformerMixin, BaseEstimator):
    """Subtract the training-only RDHS-by-observation-month rainfall mean.

    rain_lag4 is rainfall observed at the input week. Historical source month
    columns refer to the Week_End month of the lagged observation, not
    the input or target month. Climatology groups by the input Week_End month. Unseen district/month combinations fail explicitly.
    """
    def fit(self, X, y=None):
        _require(X, ['District','Week_Start','Week_End','rain_lag4'])
        out = X[['District','Week_Start','Week_End','rain_lag4']].copy()
        if out['District'].isna().any() or out.duplicated(['District','Week_Start']).any():
            raise ValueError('Expected one rainfall observation per district/week.')
        _finite(out, ['rain_lag4'])
        out['Calendar_Month'] = _dates(out['Week_End']).dt.month
        self.climatology_ = out.groupby(['District','Calendar_Month'])['rain_lag4'].mean().rename('Mean_Weekly_Rainfall_mm')
        return self

    def transform(self, X):
        check_is_fitted(self,'climatology_')
        needed = ['District'] + [f'rain_lag{l}' for l in ANOMALY_LAGS] + [f'rain_source_month_lag{l}' for l in ANOMALY_LAGS]
        _require(X, needed)
        _finite(X, needed[1:])
        out = X.copy()
        for lag in ANOMALY_LAGS:
            months = out[f'rain_source_month_lag{lag}']
            if not ((months % 1 == 0) & months.between(1,12)).all():
                raise ValueError('Invalid historical rainfall observation month.')
            index = pd.MultiIndex.from_arrays([out['District'],months.astype(int)],names=['District','Calendar_Month'])
            mean = self.climatology_.reindex(index).to_numpy()
            if not np.isfinite(mean).all():
                raise ValueError('Training climatology does not cover a historical RDHS/month.')
            out[f'rain_anom_lag{lag}'] = out[f'rain_lag{lag}'].to_numpy() - mean
        return out


class GeographicCoordinateTransformer(TransformerMixin, BaseEstimator):
    """Use verified representative RDHS weather sampling coordinates (not labels)."""
    def __init__(self, coordinates=None):
        self.coordinates = coordinates

    def fit(self, X, y=None):
        _require(X, ['District'])
        if X['District'].isna().any():
            raise ValueError('Missing RDHS.')
        mapping = RDHS_COORDINATES if self.coordinates is None else self.coordinates
        districts = set(X['District'])
        if districts - set(mapping):
            raise ValueError('Missing coordinates for training RDHS.')
        self.coordinates_ = {d: tuple(mapping[d]) for d in districts}
        if any(len(v) != 2 for v in self.coordinates_.values()) or len(set(self.coordinates_.values())) != len(self.coordinates_):
            raise ValueError('Invalid or nonunique RDHS coordinate pairs.')
        if not np.isfinite(np.asarray(list(self.coordinates_.values()),dtype=float)).all():
            raise ValueError('Invalid geographic coordinate.')
        return self

    def transform(self, X):
        check_is_fitted(self, 'coordinates_')
        _require(X, ['District'])
        out = X.copy()
        for index, name in enumerate(GEO_FEATURES):
            out[name] = out['District'].map({d: v[index] for d, v in self.coordinates_.items()})
        _finite(out, GEO_FEATURES)
        return out


def make_feature_pipeline(representation='document'):
    """Separate document and compact geographic representations. Fit on training only."""
    if representation == 'document':
        steps = [('seasonality', TargetSeasonalityTransformer()),
                 ('region_encoding', RegionalOneHotTransformer())]
    elif representation == 'geographic':
        steps = [('geographic_coordinates', GeographicCoordinateTransformer())]
    else:
        raise ValueError('Unknown feature representation.')
    return Pipeline(steps + [('rainfall_anomalies', RainfallAnomalyTransformer())])


def target_week_ends(reference, raw_calendar):
    """Look up actual target reporting-week end dates, not fixed day offsets."""
    calendar = raw_calendar[['District','Week_Start','Week_End']].copy()
    calendar['Week_Start'] = _dates(calendar['Week_Start'])
    calendar['Week_End'] = _dates(calendar['Week_End'])
    if calendar.duplicated(['District','Week_Start']).any():
        raise ValueError('Duplicate reporting calendar entries.')
    lookup = calendar.rename(columns={'Week_Start':'Target_Week_Start','Week_End':'Target_Week_End'})
    key = reference[['District','Target_Week_Start']].copy()
    key['Target_Week_Start'] = _dates(key['Target_Week_Start'])
    result = key.merge(lookup,on=['District','Target_Week_Start'],how='left',validate='many_to_one',sort=False)
    if result['Target_Week_End'].isna().any():
        raise ValueError('Target reporting week end missing from the source calendar.')
    result.index = reference.index
    return result['Target_Week_End']


def filter_by_cutoff(reference, raw_calendar, cutoff=FINALIZATION_CUTOFF):
    """Exclude labels not available by the explicitly declared finalization cutoff."""
    ends = target_week_ends(reference, raw_calendar)
    eligible = ends.le(pd.Timestamp(cutoff))
    excluded = reference.loc[~eligible, ['Record_ID','District','Week_Start','Target_Week_Start']].copy()
    excluded['Target_Week_End'] = ends[~eligible]
    return reference.loc[eligible].copy().reset_index(drop=True), excluded.reset_index(drop=True)


def _normalise_reference(reference):
    _require(reference, METADATA+[TARGET])
    ref = reference[METADATA+[TARGET]].copy().reset_index(drop=True)
    for col in DATE_COLUMNS:
        ref[col] = _dates(ref[col])
    if not ref.Record_ID.is_unique or ref.duplicated(['District','Week_Start']).any():
        raise ValueError('Reference records are not unique.')
    return ref


def _align_inputs(ref, generated):
    lag_cols = [f'cases_lag{l}' for l in range(4,7)] + [f'{p}_lag{l}' for p in WEATHER for l in range(4,13)] + [f'rain_source_month_lag{l}' for l in ANOMALY_LAGS]
    g = generated[['District','Week_Start','Week_End','Zone']+lag_cols].rename(columns={'Zone':'_source_zone','Week_End':'_source_end'}).copy()
    g['_source_end'] = _dates(g['_source_end'])
    out = ref[METADATA].merge(g,on=['District','Week_Start'],how='left',validate='one_to_one',sort=False,indicator=True)
    if not out['_merge'].eq('both').all() or not out['_source_zone'].eq(out['Zone']).all() or not out['_source_end'].eq(out['Week_End']).all():
        raise ValueError('Source/reference record, zone, or week-end mismatch.')
    if not out['Record_ID'].equals(ref['Record_ID']):
        raise ValueError('Reference row order changed.')
    _finite(out,lag_cols)
    return out.drop(columns=['_merge','_source_zone','_source_end'])


def build_fold(raw_history, train_reference, validation_reference, feature_sets, representation="document", cutoff=FINALIZATION_CUTOFF):
    """Construct A-D fold datasets. Raw observations supplied only for lag lookup.

    References must be the eligible records for this fold, with target dates and
    target values. The known target date is used for seasonality; the numeric
    target is reattached only after every transformer finishes. For a temporal
    inner fold, pass its own references to create new fitted transformers.
    """
    train_ref, val_ref = map(_normalise_reference,(train_reference,validation_reference))
    if set(train_ref.Record_ID) & set(val_ref.Record_ID):
        raise ValueError('Overlapping training and validation records.')
    train_ends = target_week_ends(train_ref, raw_history)
    val_ends = target_week_ends(val_ref, raw_history)
    if not (train_ends.le(pd.Timestamp(cutoff)).all() and val_ends.le(pd.Timestamp(cutoff)).all()):
        raise ValueError('Finalization cutoff violation: target week ends after cutoff.')
    if train_ref.Week_Start.max() >= val_ref.Week_Start.min() or train_ends.max() >= val_ref.Week_Start.min():
        raise ValueError('Training target reporting period overlaps validation input weeks.')
    raw = raw_history.copy()
    raw['Week_Start'] = _dates(raw['Week_Start'])
    # Slice before any feature calculation. Validation may use newly observed
    # data through its origin, but no later observation can enter any lag.
    raw_train = raw.loc[raw.Week_Start <= train_ref.Week_Start.max()].copy()
    raw_val_history = raw.loc[raw.Week_Start <= val_ref.Week_Start.max()].copy()
    lag_transformer = ReportingLagTransformer().fit(raw_train)
    inputs_train = _align_inputs(train_ref, lag_transformer.transform(raw_train))
    inputs_val = _align_inputs(val_ref, lag_transformer.transform(raw_val_history))
    pipeline = make_feature_pipeline(representation)
    # Standard sklearn fit/transform; the target count is never passed to fit.
    engineered_train = pipeline.fit_transform(inputs_train)
    engineered_val = pipeline.transform(inputs_val)
    output = {}
    for split, data, ref in [('train',engineered_train,train_ref),('validation',engineered_val,val_ref)]:
        output[split] = {}
        for set_name, spec in feature_sets.items():
            features = spec['features'] if isinstance(spec,dict) else spec
            _finite(data,features)
            frame = data[METADATA+list(features)].copy()
            frame[TARGET] = ref[TARGET].to_numpy()
            output[split][set_name] = frame
    return output, lag_transformer, pipeline

