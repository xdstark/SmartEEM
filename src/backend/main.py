from __future__ import annotations

import io
import json
import os
import zipfile
from typing import Any, Dict, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from backend.docs import HELP_CONTENT, SCRIPT_REFERENCE
from backend.serializers import (
    chat_attachment_payload,
    chat_session_payload,
    context_block_payload,
    dataframe_payload,
    datasets_summary,
    matrix_payload,
    parafac_payload,
    pca_payload,
    script_feature_set_payload,
    stern_volmer_payload,
)
from backend.state import workspace_service
from core.advanced_analysis import AdvancedAnalyzer
from core.features import FEATURE_METADATA, FeatureExtractor


DEFAULT_ALLOWED_ORIGINS = [
    "http://127.0.0.1",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:8000",
    "http://localhost",
    "http://localhost:5173",
    "http://localhost:8000",
]
allowed_origins = [
    item.strip()
    for item in os.environ.get("SMARTEEM_ALLOWED_ORIGINS", ",".join(DEFAULT_ALLOWED_ORIGINS)).split(",")
    if item.strip()
]

app = FastAPI(title="SmartEEM API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _figure_png(draw: Any) -> bytes:
    figure = plt.figure(figsize=(7.5, 5.5), dpi=160)
    try:
        draw(figure)
        buffer = io.BytesIO()
        figure.tight_layout()
        figure.savefig(buffer, format="png", bbox_inches="tight")
        return buffer.getvalue()
    finally:
        plt.close(figure)


def _add_numeric_heatmap(archive: zipfile.ZipFile, name: str, frame: pd.DataFrame, title: str) -> None:
    numeric = frame.select_dtypes(include="number")
    if numeric.empty:
        return

    def draw(figure):
        axis = figure.add_subplot(111)
        image = axis.imshow(numeric.to_numpy(dtype=float), aspect="auto", cmap="viridis")
        axis.set_title(title)
        axis.set_xticks(range(len(numeric.columns)))
        axis.set_xticklabels(numeric.columns, rotation=60, ha="right", fontsize=8)
        axis.set_yticks(range(len(numeric.index)))
        axis.set_yticklabels([str(value) for value in numeric.index], fontsize=7)
        figure.colorbar(image, ax=axis, shrink=0.8)

    archive.writestr(name, _figure_png(draw))


def _write_json(archive: zipfile.ZipFile, name: str, payload: Dict[str, Any]) -> None:
    archive.writestr(
        name,
        json.dumps(
            payload,
            indent=2,
            default=lambda value: value.item() if hasattr(value, "item") else value.tolist() if hasattr(value, "tolist") else str(value),
        ).encode("utf-8"),
    )


def _job_payload(job) -> Dict[str, Any]:
    return {
        "job_id": job.job_id,
        "job_type": job.job_type,
        "scope_region": job.scope_region,
        "status": job.status,
        "progress": job.progress,
        "message": job.message,
        "error": job.error,
    }


def _serialize_job_result(job) -> Dict[str, Any]:
    result = job.result
    if job.job_type == "batch":
        return {"scope_region": result["scope_region"], "table": dataframe_payload(result["table"])}
    if job.job_type == "statistics":
        return {
            "correlation": dataframe_payload(result["correlation"].reset_index(names="Variable")),
            "hca": {
                "labels": result["hca"]["labels"],
                "matrix": result["hca"]["matrix"].tolist(),
                "column_labels": result["hca"].get("column_labels", []),
                "linkage": result["hca"]["linkage"].tolist(),
                "dendrogram": result["hca"].get("dendrogram", {}),
                "mode": result["mode"],
                "method": result["method"],
                "metric": result["metric"],
                "scaling": result.get("scaling", result["hca"].get("scaling", "none")),
            },
        }
    if job.job_type == "pca":
        return pca_payload(result)
    if job.job_type == "parafac":
        payload = parafac_payload(result)
        payload.pop("reconstructed_mean", None)
        payload.pop("component_reconstructed", None)
        payload["reconstruction_ready"] = True
        return payload
    if job.job_type == "stern_volmer":
        return stern_volmer_payload(result)
    if job.job_type == "script":
        return {
            "table": dataframe_payload(result["table"]),
            "summaries": result["summaries"],
            "scope_region": result.get("scope_region"),
            "aux_file_ids": result.get("aux_file_ids", []),
            "column_schema": result.get("column_schema", []),
            "sample_coverage": result.get("sample_coverage", 0),
        }
    if job.job_type in {"ml_export", "report"}:
        return {"download_ready": True}
    return {"result": result}


def _workspace_payload() -> Dict[str, Any]:
    workspace_service.ensure_workspace_loaded()
    analysis_state = {
        "batch": {
            scope: {"scope_region": scope, "table": dataframe_payload(frame)}
            for scope, frame in workspace_service.state.batch_results.items()
        },
        "statistics": {
            scope: {
                "correlation": dataframe_payload(result["correlation"].reset_index(names="Variable")),
                "hca": {
                    "labels": result["hca"]["labels"],
                    "matrix": result["hca"]["matrix"].tolist() if hasattr(result["hca"]["matrix"], "tolist") else result["hca"]["matrix"],
                    "column_labels": result["hca"].get("column_labels", []),
                    "linkage": result["hca"]["linkage"].tolist() if hasattr(result["hca"]["linkage"], "tolist") else result["hca"]["linkage"],
                    "mode": result["mode"],
                    "method": result["method"],
                    "metric": result["metric"],
                },
            }
            for scope, result in workspace_service.state.stats_results.items()
        },
        "pca": {scope: pca_payload(result) for scope, result in workspace_service.state.pca_results.items()},
        "parafac": {
            scope: {**{key: value for key, value in parafac_payload(result).items() if key not in {"reconstructed_mean", "component_reconstructed"}}, "reconstruction_ready": True}
            for scope, result in workspace_service.state.parafac_results.items()
        },
        "stern_volmer": {scope: stern_volmer_payload(result) for scope, result in workspace_service.state.sv_results.items()},
    }
    return {
        "workspace": workspace_service.workspace_summary(),
        "datasets": datasets_summary(workspace_service.state.datasets),
        "aux_files": [record.to_payload() for record in workspace_service.state.aux_files.values()],
        "script_feature_sets": [script_feature_set_payload(feature_set, include_table=False) for feature_set in workspace_service.list_script_feature_sets()],
        "frontend_state": workspace_service.state.frontend_state,
        "analysis_state": analysis_state,
    }


def _chat_payload() -> Dict[str, Any]:
    sessions = workspace_service.list_chat_sessions()
    active = workspace_service.get_chat_session().session_id if sessions else ""
    return {
        "sessions": [chat_session_payload(session) for session in sessions],
        "active_session_id": active,
        "attachments": [chat_attachment_payload(attachment) for attachment in workspace_service.state.chat_attachments.values()],
        "context_blocks": [context_block_payload(block) for block in workspace_service.list_chat_context_blocks()],
    }


def _evidence_cards(
    context_blocks: list[Dict[str, Any]],
    attachments: list[Dict[str, Any]],
    web_used: bool,
) -> list[Dict[str, Any]]:
    cards = []
    for block in context_blocks:
        cards.append(
            {
                "source_type": "analysis_result",
                "source_label": block.get("title", "Analysis result"),
                "module_name": block.get("source_module", "Analysis"),
                "scope": block.get("scope_region", "full"),
                "sample_ids": block.get("sample_ids", []),
                "confidence_note": "Derived from selected SmartEEM analysis results.",
            }
        )
    for attachment in attachments:
        cards.append(
            {
                "source_type": "attachment",
                "source_label": attachment.get("name", "Attachment"),
                "module_name": "Session Attachment",
                "scope": "session",
                "attachment_name": attachment.get("name", "Attachment"),
                "confidence_note": attachment.get("parsed_summary", "Uploaded by the user in the current session."),
            }
        )
    if web_used:
        cards.append(
            {
                "source_type": "web",
                "source_label": "Web search evidence",
                "module_name": "Web",
                "scope": "external",
                "confidence_note": "This response used web-derived evidence from Doubao web search.",
            }
        )
    if not cards:
        cards.append(
            {
                "source_type": "model_inference",
                "source_label": "Model inference",
                "module_name": "AI Copilot",
                "scope": "general",
                "confidence_note": "No explicit analysis results or attachments were selected; answer is based on model reasoning only.",
            }
        )
    return cards


@app.get("/api/workspace/summary")
def get_workspace_summary():
    return _workspace_payload()


@app.get("/api/project/current")
def get_current_project():
    summary = workspace_service.workspace_summary()
    return {
        "project_name": summary["project_name"],
        "project_label": summary["project_label"],
        "project_dirty": summary["project_dirty"],
        "last_saved_at": summary["last_saved_at"],
        "autosave_available": summary["autosave_available"],
    }


@app.post("/api/project/new")
def new_project():
    workspace_service.new_project()
    return _workspace_payload()


@app.post("/api/project/save")
@app.post("/api/project/save-as")
def save_project(payload: Dict[str, Any] = Body(default={})):
    project_name = payload.get("project_name") or workspace_service.state.project_name
    artifact = workspace_service.save_project_bytes(project_name=project_name, frontend_state=payload.get("frontend_state", {}))
    return Response(
        content=artifact,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{workspace_service.state.project_label}"'},
    )


@app.post("/api/project/autosave")
def autosave_project(payload: Dict[str, Any] = Body(default={})):
    workspace_service.autosave_project(frontend_state=payload.get("frontend_state", {}))
    return _workspace_payload()


@app.post("/api/project/restore-last")
def restore_last_project():
    try:
        workspace_service.restore_last_project()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _workspace_payload()


@app.post("/api/project/load")
async def load_project(file: UploadFile = File(...)):
    try:
        workspace_service.load_workspace(await file.read())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _workspace_payload()


@app.post("/api/workspace/upload")
async def upload_workspace_files(files: list[UploadFile] = File(...)):
    for file in files:
        workspace_service.add_uploaded_file(file.filename, await file.read())
    workspace_service.rebuild_datasets()
    return get_workspace_summary()


@app.delete("/api/workspace/files/{filename}")
def remove_workspace_file(filename: str):
    workspace_service.remove_uploaded_file(filename)
    return get_workspace_summary()


@app.delete("/api/workspace/files")
def clear_workspace_files():
    workspace_service.clear_uploaded_files()
    return get_workspace_summary()


@app.post("/api/workspace/processing")
def update_processing_config(payload: Dict[str, Any]):
    workspace_service.state.processing.clip_enabled = bool(payload.get("clip_enabled", True))
    workspace_service.state.processing.clip_threshold = float(payload.get("clip_threshold", 0.0))
    workspace_service.state.processing.roi_enabled = bool(payload.get("roi_enabled", False))
    roi_bounds = payload.get("roi_bounds")
    workspace_service.state.processing.roi_bounds = tuple(roi_bounds) if roi_bounds else None
    workspace_service.rebuild_datasets()
    return get_workspace_summary()


@app.get("/api/alignment/audit")
def get_alignment_audit():
    return workspace_service.audit_alignment()


@app.post("/api/alignment/confirm")
def confirm_alignment(payload: Dict[str, Any]):
    try:
        profile = workspace_service.confirm_alignment(
            mode=payload.get("mode", "interpolate_to_reference"),
            reference_sample_id=payload.get("reference_sample_id"),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"alignment_profile": profile, "workspace": workspace_service.workspace_summary()}


@app.get("/api/datasets")
def list_datasets():
    return {"datasets": datasets_summary(workspace_service.state.datasets)}


@app.get("/api/datasets/view")
def get_dataset_view(sample_id: str, scope_region: str = "full", include_sfs: bool = False, delta_lambda: float = 60.0):
    dataset = next((item for item in workspace_service.state.datasets if item.sample_id == sample_id), None)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Unknown sample.")
    scope = workspace_service.resolve_scope_for_viewing(scope_region)
    frame = dataset.get_scope_frame(scope)
    try:
        feature_map = {**FeatureExtractor.calculate_indices(frame), **FeatureExtractor.calculate_peaks(frame)}
    except Exception as exc:
        feature_map = {"FeatureError": str(exc)}
    payload = {
        "sample_id": sample_id,
        "scope_region": scope.region,
        "data_space": scope.space,
        "heatmap": matrix_payload(frame),
        "features": feature_map,
    }
    if include_sfs:
        try:
            payload["sfs"] = dataframe_payload(FeatureExtractor.get_sfs(frame, delta_lambda).reset_index(names="Excitation"))
        except Exception as exc:
            payload["sfs"] = {"columns": [], "rows": [], "row_count": 0, "error": str(exc)}
    return payload


@app.get("/api/datasets/compare")
def compare_datasets(sample_ids: str, scope_region: str = "full", include_sfs: bool = False, delta_lambda: float = 60.0):
    ids = [item.strip() for item in sample_ids.split(",") if item.strip()]
    try:
        result = workspace_service.compare_datasets(ids, scope_region, include_sfs, delta_lambda)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    payload = {
        "scope_region": result.get("scope_region", workspace_service.resolve_scope(scope_region).region),
        "data_space": result.get("data_space", workspace_service.resolve_scope(scope_region).space),
        "samples": [],
        "feature_table": dataframe_payload(pd.DataFrame(result["features"])),
    }
    for sample in result["samples"]:
        item = {
            "sample_id": sample["sample_id"],
            "heatmap": matrix_payload(sample["frame"]),
            "features": sample["features"],
        }
        if "sfs" in sample:
            item["sfs"] = dataframe_payload(sample["sfs"].reset_index(names="Excitation"))
        payload["samples"].append(item)
    if "difference" in result:
        payload["difference"] = matrix_payload(result["difference"])
    if "relative_difference" in result:
        payload["relative_difference"] = matrix_payload(result["relative_difference"].fillna(0.0))
    return payload


@app.post("/api/analysis/batch")
def run_batch_analysis(payload: Dict[str, Any]):
    job = workspace_service.create_batch_job(payload.get("scope_region", "full"), payload.get("fri_regions"))
    return _job_payload(job)


@app.post("/api/analysis/statistics")
def run_statistics(payload: Dict[str, Any]):
    job = workspace_service.create_stats_job(
        payload.get("scope_region", "full"),
        payload.get("mode", "spectral"),
        payload.get("method", "average"),
        payload.get("metric", "correlation"),
        payload.get("scaling", "autoscale"),
    )
    return _job_payload(job)


@app.post("/api/analysis/pca")
def run_pca(payload: Dict[str, Any]):
    job = workspace_service.create_pca_job(
        payload.get("scope_region", "full"),
        int(payload.get("n_components", 3)),
        payload.get("scaling", "autoscale"),
        mode=payload.get("mode", "spectral"),
    )
    return _job_payload(job)


@app.post("/api/analysis/parafac")
def run_parafac(payload: Dict[str, Any]):
    split_half_enabled = bool(payload.get("split_half_enabled", False))
    job = workspace_service.create_parafac_job(
        payload.get("scope_region", "full"),
        int(payload.get("rank", 3)),
        int(payload.get("n_starts", 10)),
        int(payload.get("split_half_repeats", 3)) if split_half_enabled else 0,
        int(payload.get("random_seed", 42)),
        auto_rank=bool(payload.get("auto_rank", False)),
        rank_min=int(payload.get("rank_min", 2)),
        rank_max=int(payload.get("rank_max", 7)),
        corcondia_threshold_pct=float(payload.get("corcondia_threshold_pct", 40.0)),
    )
    return _job_payload(job)


@app.get("/api/analysis/parafac/reconstruction")
def get_parafac_reconstruction(scope_region: str = "full"):
    result = workspace_service.state.parafac_results.get(scope_region)
    if result is None:
        raise HTTPException(status_code=404, detail="Run PARAFAC first.")
    return {
        "reconstructed_mean": matrix_payload(result["reconstructed_mean"]),
        "component_reconstructed": [matrix_payload(frame) for frame in result.get("component_reconstructed", [])],
    }


@app.post("/api/analysis/stern-volmer/metadata")
async def upload_stern_volmer_metadata(file: UploadFile = File(...)):
    content = await file.read()
    workspace_service.state.sv_metadata_df = pd.read_excel(io.BytesIO(content)) if file.filename.lower().endswith(".xlsx") else pd.read_csv(io.BytesIO(content))
    workspace_service.mark_dirty()
    return {"columns": workspace_service.state.sv_metadata_df.columns.tolist(), "row_count": int(len(workspace_service.state.sv_metadata_df))}


@app.post("/api/workspace/labels")
async def upload_labels(file: UploadFile = File(...)):
    content = await file.read()
    workspace_service.state.labels_df = pd.read_excel(io.BytesIO(content)) if file.filename.lower().endswith(".xlsx") else pd.read_csv(io.BytesIO(content))
    workspace_service.mark_dirty()
    return {"columns": workspace_service.state.labels_df.columns.tolist(), "row_count": int(len(workspace_service.state.labels_df))}


@app.post("/api/analysis/stern-volmer")
def run_stern_volmer(payload: Dict[str, Any]):
    job = workspace_service.create_stern_volmer_job(
        payload.get("scope_region", "full"),
        payload.get("feature"),
        payload.get("fit_mode", "stern_volmer"),
        float(payload["explicit_f0"]) if payload.get("explicit_f0") not in {None, ""} else None,
        x_feature=payload.get("x_feature"),
    )
    return _job_payload(job)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    try:
        job = workspace_service.jobs.get(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    payload = _job_payload(job)
    if job.status == "completed":
        try:
            payload["result"] = _serialize_job_result(job)
        except Exception as exc:
            payload["status"] = "failed"
            payload["error"] = f"Result serialization failed: {exc}"
            payload["message"] = payload["error"]
    return payload


@app.get("/api/export/batch")
def export_batch(scope_region: str = "full"):
    result = workspace_service.state.batch_results.get(scope_region)
    if result is None:
        raise HTTPException(status_code=404, detail="Run Batch first.")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("batch_features.csv", result.to_csv(index=False).encode("utf-8"))
        _add_numeric_heatmap(archive, "batch_feature_heatmap.png", result.set_index("SampleID") if "SampleID" in result.columns else result, "Heatmap of Batch-Derived EEM Features")
    return Response(content=buffer.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="SmartEEM_Batch_{scope_region}.zip"'})


@app.get("/api/analysis/batch/current")
def get_current_batch(scope_region: str = "full"):
    workspace_service.ensure_workspace_loaded()
    if not workspace_service.state.datasets:
        raise HTTPException(status_code=400, detail="No datasets loaded.")
    try:
        result = workspace_service.state.batch_results.get(scope_region)
        if result is None or result.empty:
            scope = workspace_service.resolve_scope(scope_region)
            result = build_feature_table(
                workspace_service.state.datasets,
                scope,
                include_indices=True,
                include_fri=True,
            )
            workspace_service.state.batch_results[scope_region] = result
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Run Feature Calculation first.")
    return {"scope_region": scope_region, "table": dataframe_payload(result)}


@app.get("/api/export/statistics")
def export_statistics(scope_region: str = "full"):
    result = workspace_service.state.stats_results.get(scope_region)
    if result is None:
        raise HTTPException(status_code=404, detail="Run Statistics first.")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        correlation = result["correlation"].reset_index(names="Variable")
        archive.writestr("correlation_matrix.csv", correlation.to_csv(index=False).encode("utf-8"))
        _write_json(
            archive,
            "hca_summary.json",
            {
                "mode": result["mode"],
                "method": result["method"],
                "metric": result["metric"],
                "labels": result["hca"]["labels"],
            },
        )
        _add_numeric_heatmap(archive, "correlation_heatmap.png", result["correlation"], "Correlation Matrix of Batch-Derived Fluorescence Variables")
    return Response(content=buffer.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="SmartEEM_Statistics_{scope_region}.zip"'})


@app.get("/api/export/pca")
def export_pca(scope_region: str = "full"):
    result = workspace_service.state.pca_results.get(scope_region)
    if result is None:
        raise HTTPException(status_code=404, detail="Run PCA first.")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("scores.csv", result["scores"].reset_index(names="SampleID").to_csv(index=False).encode("utf-8"))
        archive.writestr("outliers.csv", result["outliers"].to_csv(index=False).encode("utf-8"))
        _write_json(
            archive,
            "summary.json",
            {
                "eigenvalues": result["eigenvalues"].tolist(),
                "explained_variance_ratio": result["explained_variance_ratio"].tolist(),
                "cumulative_explained_variance": result["cumulative_explained_variance"].tolist(),
            },
        )
        for idx, loading in enumerate(result["loadings"], start=1):
            archive.writestr(f"loadings_pc{idx}.csv", loading.to_csv().encode("utf-8"))
            _add_numeric_heatmap(archive, f"loading_pc{idx}.png", loading, f"Principal Component {idx} Loading Map")

        def draw_scores(figure):
            axis = figure.add_subplot(111)
            scores = result["scores"]
            axis.scatter(scores.iloc[:, 0], scores.iloc[:, 1], color="#1b4332")
            for sample_id, row in scores.iterrows():
                axis.annotate(str(sample_id), (row.iloc[0], row.iloc[1]), fontsize=8)
            axis.set_title("Principal Component Scores Plot (PC1 vs PC2)")
            axis.set_xlabel("PC1")
            axis.set_ylabel("PC2")

        archive.writestr("pca_scores.png", _figure_png(draw_scores))

        def draw_scree(figure):
            axis = figure.add_subplot(111)
            components = np.arange(1, len(result["eigenvalues"]) + 1)
            axis.bar(components, result["eigenvalues"], color="#457b9d")
            axis.set_xlabel("Component")
            axis.set_ylabel("Eigenvalue")
            axis.set_title("Scree Plot and Cumulative Explained Variance")
            twin = axis.twinx()
            twin.plot(components, result["cumulative_explained_variance"], marker="o", color="#d62828")
            twin.set_ylabel("Cumulative explained variance")

        archive.writestr("pca_scree.png", _figure_png(draw_scree))
    return Response(content=buffer.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="SmartEEM_PCA_{scope_region}.zip"'})


@app.get("/api/export/parafac")
def export_parafac(scope_region: str = "full"):
    result = workspace_service.state.parafac_results.get(scope_region)
    if result is None:
        raise HTTPException(status_code=404, detail="Run PARAFAC first.")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("sample_scores.csv", result["A_scores"].reset_index(names="SampleID").to_csv(index=False).encode("utf-8"))
        archive.writestr("emission_loadings.csv", result["B_em"].to_csv(index=False).encode("utf-8"))
        archive.writestr("excitation_loadings.csv", result["C_ex"].to_csv(index=False).encode("utf-8"))
        archive.writestr("component_peaks.csv", result["component_peaks"].to_csv(index=False).encode("utf-8"))
        archive.writestr("identifications.csv", result["identifications"].to_csv(index=False).encode("utf-8"))
        archive.writestr("component_similarity.csv", result["component_similarity"].to_csv(index=False).encode("utf-8"))
        for idx, component_frame in enumerate(result.get("component_reconstructed", []), start=1):
            archive.writestr(f"component_{idx}_reconstructed.csv", component_frame.to_csv().encode("utf-8"))
        _write_json(
            archive,
            "summary.json",
            {
                "rank": result["rank"],
                "r2": result["r2"],
                "r2_centered": result.get("r2_centered"),
                "r2_note": result.get("r2_note", ""),
                "residual_norm": result["residual_norm"],
                "corcondia": result.get("corcondia"),
                "corcondia_note": result.get("corcondia_note", ""),
                "split_half_consistency": result["split_half_consistency"],
                "support_qc": result.get("support_qc", {}),
            },
        )
        if result.get("validation_summary") is not None:
            archive.writestr("validation_summary.csv", result["validation_summary"].to_csv(index=False).encode("utf-8"))
        if result.get("random_start_summary") is not None:
            archive.writestr("random_start_summary.csv", result["random_start_summary"].to_csv(index=False).encode("utf-8"))

        def draw_parafac_scores(figure):
            axis = figure.add_subplot(111)
            scores = result["A_scores"]
            columns = list(scores.columns)
            first = columns[0]
            second = columns[1] if len(columns) > 1 else columns[0]
            axis.scatter(scores[first], scores[second], color="#1d3557")
            for label, x, y in zip(scores.index, scores[first], scores[second]):
                axis.annotate(str(label), (x, y), fontsize=8)
            axis.set_title("PARAFAC Sample Score Distribution")
            axis.set_xlabel(first)
            axis.set_ylabel(second)

        archive.writestr("parafac_scores.png", _figure_png(draw_parafac_scores))

        def draw_emission(figure):
            axis = figure.add_subplot(111)
            emission = result["B_em"]
            for column in emission.columns:
                if column == "Emission":
                    continue
                axis.plot(emission.index if emission.index.name else emission.index.to_numpy(dtype=float), emission[column], label=str(column))
            axis.set_title("PARAFAC Emission Loading Profiles")
            axis.set_xlabel("Emission (nm)")
            axis.set_ylabel("Loading")
            axis.legend(fontsize=8)

        archive.writestr("parafac_emission_loadings.png", _figure_png(draw_emission))

        def draw_excitation(figure):
            axis = figure.add_subplot(111)
            excitation = result["C_ex"]
            for column in excitation.columns:
                if column == "Excitation":
                    continue
                axis.plot(excitation.index if excitation.index.name else excitation.index.to_numpy(dtype=float), excitation[column], label=str(column))
            axis.set_title("PARAFAC Excitation Loading Profiles")
            axis.set_xlabel("Excitation (nm)")
            axis.set_ylabel("Loading")
            axis.legend(fontsize=8)

        archive.writestr("parafac_excitation_loadings.png", _figure_png(draw_excitation))
        _add_numeric_heatmap(archive, "parafac_reconstructed_mean.png", result["reconstructed_mean"], "Mean Reconstructed EEM from PARAFAC")
        for idx, component_frame in enumerate(result.get("component_reconstructed", []), start=1):
            _add_numeric_heatmap(archive, f"parafac_component_{idx}_reconstructed.png", component_frame, f"PARAFAC Component {idx} Reconstructed EEM")
        def draw_surface(figure):
            from mpl_toolkits.mplot3d import Axes3D  # noqa: F401
            axis = figure.add_subplot(111, projection="3d")
            ex = result["reconstructed_mean"].columns.to_numpy(dtype=float)
            em = result["reconstructed_mean"].index.to_numpy(dtype=float)
            ex_grid, em_grid = np.meshgrid(ex, em)
            axis.plot_surface(ex_grid, em_grid, result["reconstructed_mean"].to_numpy(dtype=float), cmap="viridis", linewidth=0, antialiased=True)
            axis.set_title("Three-Dimensional Mean Reconstructed EEM from PARAFAC")
            axis.set_xlabel("Excitation (nm)")
            axis.set_ylabel("Emission (nm)")
            axis.set_zlabel("Intensity")

        archive.writestr("parafac_reconstructed_surface.png", _figure_png(draw_surface))
        for idx, component_frame in enumerate(result.get("component_reconstructed", []), start=1):
            def draw_component_surface(figure, frame=component_frame, comp_idx=idx):
                from mpl_toolkits.mplot3d import Axes3D  # noqa: F401
                axis = figure.add_subplot(111, projection="3d")
                ex = frame.columns.to_numpy(dtype=float)
                em = frame.index.to_numpy(dtype=float)
                ex_grid, em_grid = np.meshgrid(ex, em)
                axis.plot_surface(ex_grid, em_grid, frame.to_numpy(dtype=float), cmap="viridis", linewidth=0, antialiased=True)
                axis.set_title(f"Three-Dimensional Reconstructed EEM for PARAFAC Component {comp_idx}")
                axis.set_xlabel("Excitation (nm)")
                axis.set_ylabel("Emission (nm)")
                axis.set_zlabel("Intensity")
            archive.writestr(f"parafac_component_{idx}_surface.png", _figure_png(draw_component_surface))
        if len(result.get("split_half_scores", [])):
            def draw_split_half(figure):
                axis = figure.add_subplot(111)
                repeats = np.arange(1, len(result["split_half_scores"]) + 1)
                axis.bar(repeats, result["split_half_scores"], color="#2a9d8f", label="Mean TCC")
                if result.get("split_half_tcc_em"):
                    axis.plot(repeats, result["split_half_tcc_em"], "o--", color="#e76f51", label="TCC Em")
                if result.get("split_half_tcc_ex"):
                    axis.plot(repeats, result["split_half_tcc_ex"], "s:", color="#264653", label="TCC Ex")
                axis.axhline(y=0.95, color="#e63946", linestyle="--", linewidth=1.5, label="TCC = 0.95")
                axis.set_ylim(0, 1.05)
                axis.set_title("Split-Half TCC Across Validation Repeats (Murphy et al. 2013)")
                axis.set_xlabel("Repeat")
                axis.set_ylabel("Tucker Congruence Coefficient")
                axis.legend(fontsize=8)
            archive.writestr("parafac_split_half.png", _figure_png(draw_split_half))
    return Response(content=buffer.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="SmartEEM_PARAFAC_{scope_region}.zip"'})


@app.get("/api/export/stern-volmer")
def export_stern_volmer(scope_region: str = "full"):
    result = workspace_service.state.sv_results.get(scope_region)
    if result is None:
        raise HTTPException(status_code=404, detail="Run Stern-Volmer first.")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("model_comparison.csv", result["ModelComparison"].to_csv(index=False).encode("utf-8"))
        _write_json(archive, "all_models.json", result["AllModels"])
        _write_json(archive, "best_model.json", result["BestModel"])
        archive.writestr(
            "fit_curve_data.csv",
            pd.DataFrame(
                {
                    "Concentration": result["Concentration"],
                    "Intensity": result["Intensity"],
                    "F0_over_F": result["Ratio"],
                    "Predicted": result["BestModel"]["Predicted"],
                    "Residual": result["BestModel"]["Residuals"],
                }
            ).to_csv(index=False).encode("utf-8"),
        )
        _write_json(
            archive,
            "fit_summary.json",
            {
                "FitMode": result.get("FitMode"),
                "ResponseMetric": result.get("ResponseMetric"),
                "MethodNote": result.get("MethodNote"),
            },
        )
        def draw_fit(figure):
            axis = figure.add_subplot(111)
            axis.scatter(result["Concentration"], result["Intensity"], color="#1d3557", label="Observed")
            axis.plot(result["Concentration"], result["BestModel"]["Predicted"], color="#d62828", label=result["BestModel"]["Model"])
            axis.set_title("Stern-Volmer Model Fit and Observed Fluorescence Response")
            axis.set_xlabel("[Q]")
            axis.set_ylabel(str(result.get("ResponseMetric", "Intensity")))
            axis.legend()

        archive.writestr("stern_volmer_fit.png", _figure_png(draw_fit))

        def draw_residuals(figure):
            axis = figure.add_subplot(111)
            axis.bar(result["Concentration"], result["BestModel"]["Residuals"], color="#457b9d")
            axis.set_title("Residual Distribution for the Selected Stern-Volmer Model")
            axis.set_xlabel("[Q]")
            axis.set_ylabel("Residual")

        archive.writestr("stern_volmer_residuals.png", _figure_png(draw_residuals))
    return Response(content=buffer.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="SmartEEM_SternVolmer_{scope_region}.zip"'})


@app.get("/api/export/ml")
@app.post("/api/export/ml")
def export_ml(scope_region: str = "full", payload: Optional[Dict[str, Any]] = None):
    if payload:
        scope_region = str(payload.get("scope_region", scope_region))
    job = workspace_service.create_ml_export_job(scope_region, options=payload or {})
    return _job_payload(job)


@app.get("/api/export/report")
@app.post("/api/export/report")
def export_report(scope_region: str = "full", payload: Optional[Dict[str, Any]] = None):
    if payload:
        scope_region = str(payload.get("scope_region", scope_region))
    job = workspace_service.create_report_job(scope_region, report_options=payload or {})
    return _job_payload(job)


@app.get("/api/export/download/{job_id}")
def download_job_artifact(job_id: str):
    job = workspace_service.jobs.get(job_id)
    if job.status != "completed" or job.result is None:
        raise HTTPException(status_code=400, detail="Artifact is not ready.")
    filename = "artifact.bin"
    media_type = "application/octet-stream"
    if job.job_type == "ml_export":
        filename = "SmartEEM_ML_Export.zip"
        media_type = "application/zip"
    elif job.job_type == "report":
        filename = "SmartEEM_Report.html"
        media_type = "text/html; charset=utf-8"
    return Response(content=job.result, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.post("/api/script/aux-files")
async def upload_aux_file(file: UploadFile = File(...)):
    record = workspace_service.add_aux_file(file.filename, await file.read())
    return record.to_payload()


@app.get("/api/script/reference")
def get_script_reference():
    return SCRIPT_REFERENCE


@app.post("/api/script/run")
def run_script(payload: Dict[str, Any]):
    job = workspace_service.create_script_job(
        payload.get("scope_region", "full"),
        payload.get("code", ""),
        aux_file_ids=payload.get("aux_file_ids", []),
    )
    return _job_payload(job)


@app.get("/api/script/feature-sets")
def list_script_feature_sets():
    return {"feature_sets": [script_feature_set_payload(feature_set) for feature_set in workspace_service.list_script_feature_sets()]}


@app.post("/api/script/feature-sets")
def create_script_feature_set(payload: Dict[str, Any]):
    table_rows = payload.get("table_rows", [])
    if not table_rows:
        raise HTTPException(status_code=400, detail="Feature set preview is empty.")
    table = pd.DataFrame(table_rows)
    workspace_service._validate_script_feature_table(table)
    feature_set = workspace_service.save_script_feature_set(
        name=str(payload.get("name", "")).strip(),
        description=str(payload.get("description", "")),
        scope_region=str(payload.get("scope_region", "full")),
        code=str(payload.get("code", "")),
        table=table,
        summaries=list(payload.get("summaries", [])),
        aux_file_ids=list(payload.get("aux_file_ids", [])),
        feature_set_id=payload.get("feature_set_id"),
        duplicate=bool(payload.get("duplicate", False)),
    )
    return script_feature_set_payload(feature_set)


@app.put("/api/script/feature-sets/{feature_set_id}")
def update_script_feature_set(feature_set_id: str, payload: Dict[str, Any]):
    table_rows = payload.get("table_rows", [])
    if not table_rows:
        raise HTTPException(status_code=400, detail="Feature set preview is empty.")
    table = pd.DataFrame(table_rows)
    workspace_service._validate_script_feature_table(table)
    feature_set = workspace_service.save_script_feature_set(
        name=str(payload.get("name", "")).strip(),
        description=str(payload.get("description", "")),
        scope_region=str(payload.get("scope_region", "full")),
        code=str(payload.get("code", "")),
        table=table,
        summaries=list(payload.get("summaries", [])),
        aux_file_ids=list(payload.get("aux_file_ids", [])),
        feature_set_id=feature_set_id,
        duplicate=False,
    )
    return script_feature_set_payload(feature_set)


@app.delete("/api/script/feature-sets/{feature_set_id}")
def delete_script_feature_set(feature_set_id: str):
    workspace_service.delete_script_feature_set(feature_set_id)
    return {"status": "deleted"}


@app.post("/api/script/feature-sets/{feature_set_id}/rerun")
def rerun_script_feature_set(feature_set_id: str):
    feature_set = workspace_service.state.script_feature_sets.get(feature_set_id)
    if feature_set is None:
        raise HTTPException(status_code=404, detail="Unknown feature set.")
    aux_file_ids = [item["aux_id"] for item in feature_set.aux_dependencies]
    job = workspace_service.create_script_job(feature_set.scope_region, feature_set.code, aux_file_ids=aux_file_ids)
    return _job_payload(job)


@app.get("/api/script/feature-sets/{feature_set_id}/download")
def download_script_feature_set(feature_set_id: str, kind: str = "csv"):
    feature_set = workspace_service.state.script_feature_sets.get(feature_set_id)
    if feature_set is None:
        raise HTTPException(status_code=404, detail="Unknown feature set.")
    if kind == "py":
        return Response(
            content=feature_set.code.encode("utf-8"),
            media_type="text/x-python; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{feature_set.name}.py"'},
        )
    return Response(
        content=feature_set.table.to_csv(index=False).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{feature_set.name}.csv"'},
    )


@app.get("/api/docs/feature-metadata")
def get_feature_metadata():
    return FEATURE_METADATA


@app.get("/api/docs/help")
def get_help():
    return HELP_CONTENT


@app.get("/api/docs/about")
def get_about():
    return HELP_CONTENT["about"]


@app.get("/api/chat/sessions")
def list_chat_sessions():
    return _chat_payload()


@app.post("/api/chat/sessions")
def create_chat_session(payload: Dict[str, Any] = Body(default={})):
    session = workspace_service.create_chat_session(payload.get("title", "New Chat"))
    return {
        "session": chat_session_payload(session),
        "active_session_id": session.session_id,
    }


@app.put("/api/chat/sessions/{session_id}")
def update_chat_session(session_id: str, payload: Dict[str, Any] = Body(default={})):
    session = workspace_service.update_chat_session(
        session_id,
        title=payload.get("title"),
        selected_block_ids=payload.get("selected_block_ids"),
        web_enabled=payload.get("web_enabled"),
    )
    return {"session": chat_session_payload(session)}


@app.delete("/api/chat/sessions/{session_id}")
def delete_chat_session(session_id: str):
    try:
        active_session_id = workspace_service.delete_chat_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "deleted", "active_session_id": active_session_id, "sessions": [chat_session_payload(item) for item in workspace_service.list_chat_sessions()]}


@app.post("/api/chat/sessions/{session_id}/duplicate")
def duplicate_chat_session(session_id: str):
    try:
        session = workspace_service.duplicate_chat_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"session": chat_session_payload(session), "active_session_id": session.session_id}


@app.post("/api/chat/sessions/{session_id}/clear")
def clear_chat_session(session_id: str):
    session = workspace_service.clear_chat_session(session_id)
    return {"session": chat_session_payload(session)}


@app.get("/api/chat/context-blocks")
def list_chat_context_blocks():
    return {"blocks": [context_block_payload(block) for block in workspace_service.list_chat_context_blocks()]}


@app.post("/api/chat/attachments")
async def upload_chat_attachment(session_id: str = Form(...), file: UploadFile = File(...)):
    attachment = workspace_service.add_chat_attachment(session_id, file.filename, await file.read(), file.content_type)
    return {"attachment": chat_attachment_payload(attachment)}


@app.delete("/api/chat/attachments/{attachment_id}")
def delete_chat_attachment(attachment_id: str):
    workspace_service.delete_chat_attachment(attachment_id)
    return {"status": "deleted"}


@app.post("/api/chat/message")
def send_chat_message(payload: Dict[str, Any]):
    session = workspace_service.get_chat_session(payload.get("session_id"))
    api_key = payload.get("api_key", "")
    model_id = payload.get("model_id", "")
    user_message = str(payload.get("message", "")).strip()
    if not user_message:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    selected_block_ids = [str(item) for item in payload.get("selected_block_ids", [])]
    transient_blocks = payload.get("transient_context_blocks", [])
    selected_blocks = workspace_service.build_selected_context_blocks(selected_block_ids, transient_blocks)
    attachment_ids = [str(item) for item in payload.get("attachment_ids", session.attachment_ids)]
    attachments = [workspace_service.state.chat_attachments[item].to_payload() for item in attachment_ids if item in workspace_service.state.chat_attachments]
    web_enabled = bool(payload.get("web_enabled", session.web_enabled))

    messages = AdvancedAnalyzer.build_copilot_messages(
        user_message=user_message,
        context_blocks=[block.to_payload() for block in selected_blocks],
        attachments=attachments,
        web_enabled=web_enabled,
        message_history=[message.to_payload() for message in session.messages],
    )

    image_bytes = None
    for attachment_id in attachment_ids:
        attachment = workspace_service.state.chat_attachments.get(attachment_id)
        if attachment and attachment.attachment_kind == "image" and attachment.storage_path and os.path.exists(attachment.storage_path):
            with open(attachment.storage_path, "rb") as handle:
                image_bytes = handle.read()
            break

    reply_payload = AdvancedAnalyzer.chat_with_doubao(
        api_key,
        model_id,
        messages,
        image_bytes=image_bytes,
        web_enabled=web_enabled,
    )
    reply_text = str(reply_payload.get("text", ""))
    web_used = bool(reply_payload.get("web_used", False))
    evidence_cards = _evidence_cards([block.to_payload() for block in selected_blocks], attachments, web_used)
    session = workspace_service.register_chat_exchange(
        session.session_id,
        user_message,
        reply_text,
        evidence_cards,
        selected_block_ids,
        attachment_ids,
        web_enabled,
    )
    workspace_service.update_chat_frontend_state(payload.get("chat_state", workspace_service.state.frontend_state.get("chat", {})))
    return JSONResponse(
        {
            "assistant_message": {"role": "assistant", "content": reply_text, "evidence_cards": evidence_cards},
            "evidence_cards": evidence_cards,
            "used_block_ids": [block.block_id for block in selected_blocks],
            "used_attachment_ids": attachment_ids,
            "web_used": web_used,
            "session": chat_session_payload(session),
        }
    )
