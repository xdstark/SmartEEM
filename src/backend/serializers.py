from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

import numpy as np
import pandas as pd

from core.models import AIContextBlock, ChatAttachment, ChatSession, EEMDataset, GridAudit, ScriptFeatureSet
from core.utils import json_safe as _json_safe


def dataframe_payload(df: Optional[pd.DataFrame], limit: Optional[int] = None) -> Dict[str, Any]:
    if df is None:
        return {"columns": [], "rows": [], "row_count": 0}
    frame = df.head(limit) if limit is not None else df
    rows = [{key: _json_safe(value) for key, value in row.items()} for row in frame.to_dict(orient="records")]
    return {"columns": frame.columns.tolist(), "rows": rows, "row_count": int(len(df))}


def matrix_payload(df: pd.DataFrame) -> Dict[str, Any]:
    """Serialize EEM matrix for Plotly. CSV/OMP grids often contain NaN; raw NaN in nested
    lists breaks JSON encoding (500). Use json_safe for all numeric payloads.
    """
    if df is None or df.size == 0:
        return {"ex": [], "em": [], "z": [], "zmin": None, "zmax": None}
    values = df.to_numpy(dtype=float)
    finite = values[np.isfinite(values)]
    zmin = float(np.nanmin(finite)) if finite.size else None
    zmax = float(np.nanmax(finite)) if finite.size else None
    if np.isneginf(values).any():
        zmin = None
    if np.isposinf(values).any():
        zmax = None
    return {
        "ex": _json_safe(df.columns.to_numpy(dtype=float).tolist()),
        "em": _json_safe(df.index.to_numpy(dtype=float).tolist()),
        "z": _json_safe(values),
        "zmin": _json_safe(zmin),
        "zmax": _json_safe(zmax),
    }


def audit_payload(audit: Optional[GridAudit]) -> Dict[str, Any]:
    return audit.to_dict() if audit else {}


def dataset_summary(dataset: EEMDataset) -> Dict[str, Any]:
    return {
        "sample_id": dataset.sample_id,
        "source_name": dataset.source_name,
        "instrument_type": dataset.instrument_type,
        "format_id": dataset.format_id,
        "roi_bounds": dataset.roi_bounds,
        "grid_audit": audit_payload(dataset.grid_audit),
        "has_roi": dataset.roi_data is not None,
        "has_aligned": dataset.full_aligned is not None,
    }


def datasets_summary(datasets: Iterable[EEMDataset]) -> list[Dict[str, Any]]:
    return [dataset_summary(dataset) for dataset in datasets]


def pca_payload(result: Dict[str, Any]) -> Dict[str, Any]:
    payload = {
        "scores": dataframe_payload(result["scores"].reset_index(names="SampleID")),
        "loadings": [matrix_payload(loading) for loading in result.get("loadings", [])],
        "eigenvalues": [_json_safe(value) for value in result["eigenvalues"]],
        "explained_variance_ratio": [_json_safe(value) for value in result["explained_variance_ratio"]],
        "cumulative_explained_variance": [_json_safe(value) for value in result["cumulative_explained_variance"]],
        "hotelling_t2": [_json_safe(value) for value in result["hotelling_t2"]],
        "q_residuals": [_json_safe(value) for value in result["q_residuals"]],
        "outliers": dataframe_payload(result["outliers"]),
        "support_mask": matrix_payload(result["support_mask"]) if "support_mask" in result else None,
        "support_qc": _json_safe(result.get("support_qc", {})),
        "scree": {
            "component": list(range(1, len(result["eigenvalues"]) + 1)),
            "eigenvalue": [_json_safe(value) for value in result["eigenvalues"]],
            "explained_variance_ratio": [_json_safe(value) for value in result["explained_variance_ratio"]],
            "cumulative_explained_variance": [_json_safe(value) for value in result["cumulative_explained_variance"]],
        },
        "pca_mode": result.get("pca_mode", "spectral"),
        "feature_loadings": result.get("feature_loadings", []),
    }
    return payload


def parafac_payload(result: Dict[str, Any]) -> Dict[str, Any]:
    scan = result.get("auto_rank_scan")
    return {
        "rank": int(result["rank"]),
        "r2": _json_safe(result["r2"]),
        "r2_centered": _json_safe(result.get("r2_centered")),
        "r2_note": result.get("r2_note", ""),
        "residual_norm": _json_safe(result["residual_norm"]),
        "corcondia": _json_safe(result.get("corcondia")),
        "corcondia_note": result.get("corcondia_note", ""),
        "split_half_consistency": _json_safe(result["split_half_consistency"]),
        "split_half_scores": [_json_safe(value) for value in result.get("split_half_scores", [])],
        "split_half_tcc_em": [_json_safe(value) for value in result.get("split_half_tcc_em", [])],
        "split_half_tcc_ex": [_json_safe(value) for value in result.get("split_half_tcc_ex", [])],
        "sample_diagnostics": dataframe_payload(result.get("sample_diagnostics")),
        "random_start_summary": dataframe_payload(result.get("random_start_summary")),
        "validation_summary": dataframe_payload(result.get("validation_summary")),
        "component_similarity": dataframe_payload(result["component_similarity"]),
        "component_peaks": dataframe_payload(result["component_peaks"]),
        "sample_scores": dataframe_payload(result["A_scores"].reset_index(names="SampleID")),
        "emission_loadings": dataframe_payload(result["B_em"].reset_index(names="Emission")),
        "excitation_loadings": dataframe_payload(result["C_ex"].reset_index(names="Excitation")),
        "identifications": dataframe_payload(result["identifications"]),
        "component_reconstructed": [matrix_payload(frame) for frame in result.get("component_reconstructed", [])],
        "reconstructed_mean": matrix_payload(result["reconstructed_mean"]),
        "support_mask": matrix_payload(result["support_mask"]) if "support_mask" in result else None,
        "support_qc": _json_safe(result.get("support_qc", {})),
        "auto_rank_mode": bool(result.get("auto_rank_mode", False)),
        "auto_rank_scan": dataframe_payload(scan) if isinstance(scan, pd.DataFrame) else dataframe_payload(None),
        "auto_rank_selection_note": result.get("auto_rank_selection_note", ""),
        "auto_rank_corcondia_threshold_pct": _json_safe(result.get("auto_rank_corcondia_threshold_pct")),
    }


def stern_volmer_payload(result: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "f0": _json_safe(result["F0"]),
        "fit_mode": _json_safe(result.get("FitMode")),
        "response_metric": _json_safe(result.get("ResponseMetric")),
        "method_note": _json_safe(result.get("MethodNote")),
        "concentration": [_json_safe(value) for value in result["Concentration"]],
        "intensity": [_json_safe(value) for value in result["Intensity"]],
        "ratio": [_json_safe(value) for value in result["Ratio"]],
        "model_comparison": dataframe_payload(result["ModelComparison"]),
        "best_model": _json_safe(result["BestModel"]),
        "all_models": _json_safe(result["AllModels"]),
    }


def script_feature_set_payload(feature_set: ScriptFeatureSet, include_table: bool = True) -> Dict[str, Any]:
    payload = {
        "feature_set_id": feature_set.feature_set_id,
        "name": feature_set.name,
        "description": feature_set.description,
        "scope_region": feature_set.scope_region,
        "created_at": feature_set.created_at,
        "updated_at": feature_set.updated_at,
        "aux_dependencies": _json_safe(feature_set.aux_dependencies),
        "dependency_status": feature_set.dependency_status,
        "column_schema": feature_set.column_schema,
        "sample_coverage": feature_set.sample_coverage,
        "row_count": feature_set.row_count,
        "code": feature_set.code,
        "summaries": _json_safe(feature_set.summaries),
    }
    if include_table:
        payload["table"] = dataframe_payload(feature_set.table)
    return payload


def chat_session_payload(session: ChatSession) -> Dict[str, Any]:
    return session.to_payload()


def chat_attachment_payload(attachment: ChatAttachment) -> Dict[str, Any]:
    return attachment.to_payload()


def context_block_payload(block: AIContextBlock) -> Dict[str, Any]:
    return block.to_payload()
