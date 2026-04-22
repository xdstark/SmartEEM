from __future__ import annotations

import io
import json
import re
import zipfile
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from core.models import EEMDataset, GridAudit, ProcessingConfig, ExportConfig, ScriptFeatureSet
from core.utils import json_safe as _json_safe


class PersistenceManager:
    @staticmethod
    def save_workspace(payload: Dict[str, Any]) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            manifest = PersistenceManager._make_manifest(payload)
            archive.writestr("project/manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))

            for item in manifest["raw_files"]:
                content = payload.get("raw_files", {}).get(item["name"], b"")
                archive.writestr(item["archive_path"], content)

            datasets: List[EEMDataset] = payload.get("datasets", [])
            for dataset in datasets:
                base = f"project/datasets/{dataset.sample_id}"
                PersistenceManager._write_df(archive, f"{base}/full_data.parquet", dataset.full_data)
                PersistenceManager._write_df(archive, f"{base}/full_mask.parquet", dataset.full_mask.astype(bool))
                if dataset.roi_data is not None:
                    PersistenceManager._write_df(archive, f"{base}/roi_data.parquet", dataset.roi_data)
                if dataset.roi_mask is not None:
                    PersistenceManager._write_df(archive, f"{base}/roi_mask.parquet", dataset.roi_mask.astype(bool))
                if dataset.full_aligned is not None:
                    PersistenceManager._write_df(archive, f"{base}/full_aligned.parquet", dataset.full_aligned)
                if dataset.full_aligned_mask is not None:
                    PersistenceManager._write_df(archive, f"{base}/full_aligned_mask.parquet", dataset.full_aligned_mask.astype(bool))
                if dataset.roi_aligned is not None:
                    PersistenceManager._write_df(archive, f"{base}/roi_aligned.parquet", dataset.roi_aligned)
                if dataset.roi_aligned_mask is not None:
                    PersistenceManager._write_df(archive, f"{base}/roi_aligned_mask.parquet", dataset.roi_aligned_mask.astype(bool))

            PersistenceManager._write_json(
                archive,
                "project/state/processing.json",
                _json_safe(payload.get("processing", {})),
            )
            PersistenceManager._write_json(
                archive,
                "project/state/export_config.json",
                _json_safe(payload.get("export_config", {})),
            )
            PersistenceManager._write_json(
                archive,
                "project/state/alignment.json",
                _json_safe(
                    {
                        "alignment_required": payload.get("alignment_required", False),
                        "alignment_confirmed": payload.get("alignment_confirmed", False),
                        "alignment_profile": payload.get("alignment_profile", {}),
                        "alignment_summary": payload.get("alignment_summary", {}),
                        "active_data_space": payload.get("active_data_space", "raw"),
                    }
                ),
            )
            PersistenceManager._write_json(
                archive,
                "project/frontend_state.json",
                _json_safe(payload.get("frontend_state", {})),
            )
            PersistenceManager._write_json(
                archive,
                "project/chat_sessions.json",
                _json_safe(payload.get("chat_sessions", [])),
            )
            PersistenceManager._write_json(
                archive,
                "project/chat_state.json",
                _json_safe({"active_chat_session_id": payload.get("active_chat_session_id", "")}),
            )
            PersistenceManager._write_json(
                archive,
                "project/report_options.json",
                _json_safe(payload.get("report_options", {})),
            )
            PersistenceManager._write_json(
                archive,
                "project/script_draft.json",
                _json_safe(payload.get("script_draft", {})),
            )
            PersistenceManager._write_json(
                archive,
                "project/script_selection_state.json",
                _json_safe(payload.get("script_selection_state", {})),
            )

            labels_df = payload.get("labels_df")
            if isinstance(labels_df, pd.DataFrame):
                PersistenceManager._write_df(archive, "project/state/labels.parquet", labels_df)
            sv_metadata_df = payload.get("sv_metadata_df")
            if isinstance(sv_metadata_df, pd.DataFrame):
                PersistenceManager._write_df(archive, "project/state/stern_volmer_metadata.parquet", sv_metadata_df)

            for scope_region, frame in payload.get("batch_results", {}).items():
                if isinstance(frame, pd.DataFrame):
                    PersistenceManager._write_df(archive, f"project/results/batch/{scope_region}.parquet", frame)

            for scope_region, result in payload.get("stats_results", {}).items():
                if not result:
                    continue
                PersistenceManager._write_df(archive, f"project/results/statistics/{scope_region}/correlation.parquet", result["correlation"])
                PersistenceManager._write_json(
                    archive,
                    f"project/results/statistics/{scope_region}/hca.json",
                    _json_safe(result["hca"]),
                )
                PersistenceManager._write_json(
                    archive,
                    f"project/results/statistics/{scope_region}/summary.json",
                    _json_safe(
                        {
                            "mode": result.get("mode", "spectral"),
                            "method": result.get("method", "average"),
                            "metric": result.get("metric", "correlation"),
                            "scaling": result.get("scaling", "none"),
                        }
                    ),
                )

            for scope_region, result in payload.get("pca_results", {}).items():
                if not result:
                    continue
                base = f"project/results/pca/{scope_region}"
                PersistenceManager._write_df(archive, f"{base}/scores.parquet", result["scores"])
                PersistenceManager._write_df(archive, f"{base}/outliers.parquet", result["outliers"])
                if "support_mask" in result:
                    PersistenceManager._write_df(archive, f"{base}/support_mask.parquet", result["support_mask"])
                for index, loading in enumerate(result.get("loadings", []), start=1):
                    PersistenceManager._write_df(archive, f"{base}/loadings_{index}.parquet", loading)
                PersistenceManager._write_json(
                    archive,
                    f"{base}/summary.json",
                    _json_safe(
                        {
                            "eigenvalues": result.get("eigenvalues", []),
                            "explained_variance_ratio": result.get("explained_variance_ratio", []),
                            "cumulative_explained_variance": result.get("cumulative_explained_variance", []),
                            "hotelling_t2": result.get("hotelling_t2", []),
                            "q_residuals": result.get("q_residuals", []),
                            "support_qc": result.get("support_qc", {}),
                        }
                    ),
                )

            for scope_region, result in payload.get("parafac_results", {}).items():
                if not result:
                    continue
                base = f"project/results/parafac/{scope_region}"
                PersistenceManager._write_df(archive, f"{base}/sample_scores.parquet", result["A_scores"])
                PersistenceManager._write_df(archive, f"{base}/emission_loadings.parquet", result["B_em"])
                PersistenceManager._write_df(archive, f"{base}/excitation_loadings.parquet", result["C_ex"])
                PersistenceManager._write_df(archive, f"{base}/identifications.parquet", result["identifications"])
                PersistenceManager._write_df(archive, f"{base}/component_similarity.parquet", result["component_similarity"])
                PersistenceManager._write_df(archive, f"{base}/component_peaks.parquet", result["component_peaks"])
                PersistenceManager._write_df(archive, f"{base}/reconstructed_mean.parquet", result["reconstructed_mean"])
                if "support_mask" in result:
                    PersistenceManager._write_df(archive, f"{base}/support_mask.parquet", result["support_mask"])
                if "random_start_summary" in result:
                    PersistenceManager._write_df(archive, f"{base}/random_start_summary.parquet", result["random_start_summary"])
                if "validation_summary" in result:
                    PersistenceManager._write_df(archive, f"{base}/validation_summary.parquet", result["validation_summary"])
                if "sample_diagnostics" in result and result["sample_diagnostics"] is not None:
                    PersistenceManager._write_df(archive, f"{base}/sample_diagnostics.parquet", result["sample_diagnostics"])
                if result.get("auto_rank_scan") is not None and isinstance(result["auto_rank_scan"], pd.DataFrame):
                    PersistenceManager._write_df(archive, f"{base}/auto_rank_scan.parquet", result["auto_rank_scan"])
                for index, frame in enumerate(result.get("component_reconstructed", []), start=1):
                    PersistenceManager._write_df(archive, f"{base}/component_reconstructed_{index}.parquet", frame)
                PersistenceManager._write_json(
                    archive,
                    f"{base}/summary.json",
                    _json_safe(
                        {
                            "rank": result.get("rank"),
                            "r2": result.get("r2"),
                            "residual_norm": result.get("residual_norm"),
                            "corcondia": result.get("corcondia"),
                            "split_half_consistency": result.get("split_half_consistency"),
                            "split_half_scores": result.get("split_half_scores", []),
                            "split_half_tcc_em": result.get("split_half_tcc_em", []),
                            "split_half_tcc_ex": result.get("split_half_tcc_ex", []),
                            "support_qc": result.get("support_qc", {}),
                            "auto_rank_mode": result.get("auto_rank_mode", False),
                            "auto_rank_selection_note": result.get("auto_rank_selection_note", ""),
                            "auto_rank_corcondia_threshold_pct": result.get("auto_rank_corcondia_threshold_pct"),
                        }
                    ),
                )

            for scope_region, result in payload.get("sv_results", {}).items():
                if not result:
                    continue
                base = f"project/results/stern_volmer/{scope_region}"
                PersistenceManager._write_df(archive, f"{base}/model_comparison.parquet", result["ModelComparison"])
                PersistenceManager._write_json(
                    archive,
                    f"{base}/summary.json",
                    _json_safe(
                        {
                            "F0": result.get("F0"),
                            "FitMode": result.get("FitMode"),
                            "ResponseMetric": result.get("ResponseMetric"),
                            "MethodNote": result.get("MethodNote"),
                            "Concentration": result.get("Concentration", []),
                            "Intensity": result.get("Intensity", []),
                            "Ratio": result.get("Ratio", []),
                            "BestModel": result.get("BestModel", {}),
                            "AllModels": result.get("AllModels", {}),
                        }
                    ),
                )

            aux_files = payload.get("aux_files", {})
            aux_manifest = []
            for aux_id, record in aux_files.items():
                item = {"aux_id": aux_id, "name": record.get("name", aux_id), "kind": record.get("kind", "binary"), "content_hash": record.get("content_hash", "")}
                if record.get("dataframe") is not None:
                    path = f"project/aux_files/{aux_id}.parquet"
                    PersistenceManager._write_df(archive, path, record["dataframe"])
                    item["archive_path"] = path
                elif record.get("text") is not None:
                    path = f"project/aux_files/{aux_id}.txt"
                    archive.writestr(path, str(record["text"]).encode("utf-8"))
                    item["archive_path"] = path
                aux_manifest.append(item)
            PersistenceManager._write_json(archive, "project/aux_files/manifest.json", aux_manifest)

            chat_attachments = payload.get("chat_attachments", {})
            chat_attachment_files = payload.get("chat_attachment_files", {})
            attachment_manifest = []
            for attachment_id, record in chat_attachments.items():
                archive_path = record.get("archive_path") or f"project/chat_attachments/{attachment_id}_{PersistenceManager._safe_name(record.get('name', attachment_id))}"
                if attachment_id in chat_attachment_files:
                    archive.writestr(archive_path, chat_attachment_files[attachment_id])
                item = dict(record)
                item["archive_path"] = archive_path
                attachment_manifest.append(_json_safe(item))
            PersistenceManager._write_json(archive, "project/chat_attachments/manifest.json", attachment_manifest)

            script_feature_sets = payload.get("script_feature_sets", {})
            feature_manifest = []
            for feature_set_id, feature_set in script_feature_sets.items():
                if not isinstance(feature_set, ScriptFeatureSet):
                    continue
                base = f"project/script_feature_sets/{feature_set_id}"
                archive.writestr(f"{base}/code.py", feature_set.code.encode("utf-8"))
                PersistenceManager._write_df(archive, f"{base}/table.parquet", feature_set.table)
                PersistenceManager._write_json(
                    archive,
                    f"{base}/metadata.json",
                    _json_safe(
                        {
                            "feature_set_id": feature_set.feature_set_id,
                            "name": feature_set.name,
                            "description": feature_set.description,
                            "scope_region": feature_set.scope_region,
                            "created_at": feature_set.created_at,
                            "updated_at": feature_set.updated_at,
                            "aux_dependencies": feature_set.aux_dependencies,
                            "dependency_status": feature_set.dependency_status,
                            "summaries": feature_set.summaries,
                        }
                    ),
                )
                feature_manifest.append(feature_set.to_manifest())
            PersistenceManager._write_json(archive, "project/script_feature_sets/manifest.json", feature_manifest)

            last_report_html = payload.get("last_report_html")
            if last_report_html:
                archive.writestr("project/last_report.html", last_report_html)
        return buffer.getvalue()

    @staticmethod
    def load_workspace(file_bytes: bytes) -> Dict[str, Any]:
        with zipfile.ZipFile(io.BytesIO(file_bytes), "r") as archive:
            names = set(archive.namelist())
            if "project/manifest.json" in names:
                return PersistenceManager._load_project_archive(archive)
            if "workspace/manifest.json" in names:
                return PersistenceManager._load_legacy_workspace(archive)
        raise ValueError("Unsupported SmartEEM project file.")

    @staticmethod
    def _load_project_archive(archive: zipfile.ZipFile) -> Dict[str, Any]:
        manifest = json.loads(archive.read("project/manifest.json").decode("utf-8"))
        payload: Dict[str, Any] = {
            "manifest": manifest,
            "project_name": manifest["project"].get("project_name", "Untitled"),
            "project_label": manifest["project"].get("project_label", "Untitled.smarteem"),
            "last_saved_at": manifest["project"].get("last_saved_at"),
            "frontend_state": PersistenceManager._read_optional_json(archive, "project/frontend_state.json", {}),
            "chat_sessions": PersistenceManager._read_optional_json(archive, "project/chat_sessions.json", []),
            "active_chat_session_id": PersistenceManager._read_optional_json(archive, "project/chat_state.json", {}).get("active_chat_session_id", ""),
            "report_options": PersistenceManager._read_optional_json(archive, "project/report_options.json", {}),
            "script_draft": PersistenceManager._read_optional_json(archive, "project/script_draft.json", {}),
            "script_selection_state": PersistenceManager._read_optional_json(archive, "project/script_selection_state.json", {}),
            "raw_files": {},
            "datasets": [],
            "batch_results": {},
            "stats_results": {},
            "pca_results": {},
            "parafac_results": {},
            "sv_results": {},
            "aux_files": {},
            "chat_attachments": {},
            "chat_attachment_files": {},
            "script_feature_sets": {},
        }

        for item in manifest.get("raw_files", []):
            payload["raw_files"][item["name"]] = archive.read(item["archive_path"])

        processing = PersistenceManager._read_optional_json(archive, "project/state/processing.json", {})
        payload["processing"] = ProcessingConfig(
            clip_enabled=bool(processing.get("clip_enabled", True)),
            clip_threshold=float(processing.get("clip_threshold", 0.0)),
            roi_enabled=bool(processing.get("roi_enabled", False)),
            roi_bounds=tuple(processing["roi_bounds"]) if processing.get("roi_bounds") else None,
        )

        export_config = PersistenceManager._read_optional_json(archive, "project/state/export_config.json", {})
        payload["export_config"] = ExportConfig(
            include_features=bool(export_config.get("include_features", True)),
            include_unfolded=bool(export_config.get("include_unfolded", True)),
            include_tensor=bool(export_config.get("include_tensor", True)),
            include_labels=bool(export_config.get("include_labels", True)),
        )

        alignment = PersistenceManager._read_optional_json(archive, "project/state/alignment.json", {})
        payload["alignment_required"] = bool(alignment.get("alignment_required", False))
        payload["alignment_confirmed"] = bool(alignment.get("alignment_confirmed", False))
        payload["alignment_profile"] = alignment.get("alignment_profile", {})
        payload["alignment_summary"] = alignment.get("alignment_summary", {})
        payload["active_data_space"] = alignment.get("active_data_space", "raw")

        datasets_meta = manifest.get("datasets", {})
        for sample_id, meta in datasets_meta.items():
            base = f"project/datasets/{sample_id}"
            dataset = EEMDataset(
                sample_id=sample_id,
                source_name=meta["source_name"],
                instrument_type=meta["instrument_type"],
                format_id=meta["format_id"],
                full_data=PersistenceManager._read_df(archive, f"{base}/full_data.parquet"),
                full_mask=PersistenceManager._read_df(archive, f"{base}/full_mask.parquet").astype(bool),
                meta=meta.get("meta", {}),
                roi_bounds=tuple(meta["roi_bounds"]) if meta.get("roi_bounds") else None,
            )
            dataset.roi_data = PersistenceManager._read_optional_df(archive, f"{base}/roi_data.parquet")
            dataset.roi_mask = PersistenceManager._read_optional_df(archive, f"{base}/roi_mask.parquet")
            dataset.full_aligned = PersistenceManager._read_optional_df(archive, f"{base}/full_aligned.parquet")
            dataset.full_aligned_mask = PersistenceManager._read_optional_df(archive, f"{base}/full_aligned_mask.parquet")
            dataset.roi_aligned = PersistenceManager._read_optional_df(archive, f"{base}/roi_aligned.parquet")
            dataset.roi_aligned_mask = PersistenceManager._read_optional_df(archive, f"{base}/roi_aligned_mask.parquet")
            if meta.get("grid_audit"):
                dataset.grid_audit = GridAudit(**meta["grid_audit"])
            payload["datasets"].append(dataset)

        if "project/state/labels.parquet" in archive.namelist():
            payload["labels_df"] = PersistenceManager._read_df(archive, "project/state/labels.parquet")
        if "project/state/stern_volmer_metadata.parquet" in archive.namelist():
            payload["sv_metadata_df"] = PersistenceManager._read_df(archive, "project/state/stern_volmer_metadata.parquet")

        for scope_region in manifest.get("results", {}).get("batch", []):
            payload["batch_results"][scope_region] = PersistenceManager._read_df(archive, f"project/results/batch/{scope_region}.parquet")

        for scope_region in manifest.get("results", {}).get("statistics", []):
            payload["stats_results"][scope_region] = {
                "correlation": PersistenceManager._read_df(archive, f"project/results/statistics/{scope_region}/correlation.parquet"),
                "hca": PersistenceManager._read_optional_json(archive, f"project/results/statistics/{scope_region}/hca.json", {}),
                **PersistenceManager._read_optional_json(archive, f"project/results/statistics/{scope_region}/summary.json", {}),
            }

        for scope_region in manifest.get("results", {}).get("pca", []):
            base = f"project/results/pca/{scope_region}"
            summary = PersistenceManager._read_optional_json(archive, f"{base}/summary.json", {})
            loadings = []
            index = 1
            while f"{base}/loadings_{index}.parquet" in archive.namelist():
                loadings.append(PersistenceManager._read_df(archive, f"{base}/loadings_{index}.parquet"))
                index += 1
            payload["pca_results"][scope_region] = {
                "scores": PersistenceManager._read_df(archive, f"{base}/scores.parquet"),
                "outliers": PersistenceManager._read_df(archive, f"{base}/outliers.parquet"),
                "loadings": loadings,
                "eigenvalues": np.array(summary.get("eigenvalues", []), dtype=float),
                "explained_variance_ratio": np.array(summary.get("explained_variance_ratio", []), dtype=float),
                "cumulative_explained_variance": np.array(summary.get("cumulative_explained_variance", []), dtype=float),
                "hotelling_t2": np.array(summary.get("hotelling_t2", []), dtype=float),
                "q_residuals": np.array(summary.get("q_residuals", []), dtype=float),
                "support_qc": summary.get("support_qc", {}),
                "support_mask": PersistenceManager._read_optional_df(archive, f"{base}/support_mask.parquet"),
            }

        for scope_region in manifest.get("results", {}).get("parafac", []):
            base = f"project/results/parafac/{scope_region}"
            summary = PersistenceManager._read_optional_json(archive, f"{base}/summary.json", {})
            component_frames = []
            index = 1
            while f"{base}/component_reconstructed_{index}.parquet" in archive.namelist():
                component_frames.append(PersistenceManager._read_df(archive, f"{base}/component_reconstructed_{index}.parquet"))
                index += 1
            payload["parafac_results"][scope_region] = {
                "rank": int(summary.get("rank", 0)),
                "r2": summary.get("r2"),
                "residual_norm": summary.get("residual_norm"),
                "corcondia": summary.get("corcondia"),
                "split_half_consistency": summary.get("split_half_consistency"),
                "split_half_scores": summary.get("split_half_scores", []),
                "split_half_tcc_em": summary.get("split_half_tcc_em", []),
                "split_half_tcc_ex": summary.get("split_half_tcc_ex", []),
                "A_scores": PersistenceManager._read_df(archive, f"{base}/sample_scores.parquet"),
                "B_em": PersistenceManager._read_df(archive, f"{base}/emission_loadings.parquet"),
                "C_ex": PersistenceManager._read_df(archive, f"{base}/excitation_loadings.parquet"),
                "identifications": PersistenceManager._read_df(archive, f"{base}/identifications.parquet"),
                "component_similarity": PersistenceManager._read_df(archive, f"{base}/component_similarity.parquet"),
                "component_peaks": PersistenceManager._read_df(archive, f"{base}/component_peaks.parquet"),
                "reconstructed_mean": PersistenceManager._read_df(archive, f"{base}/reconstructed_mean.parquet"),
                "component_reconstructed": component_frames,
                "support_qc": summary.get("support_qc", {}),
                "support_mask": PersistenceManager._read_optional_df(archive, f"{base}/support_mask.parquet"),
                "random_start_summary": PersistenceManager._read_optional_df(archive, f"{base}/random_start_summary.parquet"),
                "validation_summary": PersistenceManager._read_optional_df(archive, f"{base}/validation_summary.parquet"),
                "sample_diagnostics": PersistenceManager._read_optional_df(archive, f"{base}/sample_diagnostics.parquet"),
                "auto_rank_mode": bool(summary.get("auto_rank_mode", False)),
                "auto_rank_selection_note": summary.get("auto_rank_selection_note", ""),
                "auto_rank_corcondia_threshold_pct": summary.get("auto_rank_corcondia_threshold_pct"),
                "auto_rank_scan": PersistenceManager._read_optional_df(archive, f"{base}/auto_rank_scan.parquet"),
            }

        for scope_region in manifest.get("results", {}).get("stern_volmer", []):
            base = f"project/results/stern_volmer/{scope_region}"
            summary = PersistenceManager._read_optional_json(archive, f"{base}/summary.json", {})
            payload["sv_results"][scope_region] = {
                "F0": summary.get("F0"),
                "FitMode": summary.get("FitMode"),
                "ResponseMetric": summary.get("ResponseMetric"),
                "MethodNote": summary.get("MethodNote"),
                "Concentration": summary.get("Concentration", []),
                "Intensity": summary.get("Intensity", []),
                "Ratio": summary.get("Ratio", []),
                "BestModel": summary.get("BestModel", {}),
                "AllModels": summary.get("AllModels", []),
                "ModelComparison": PersistenceManager._read_df(archive, f"{base}/model_comparison.parquet"),
            }

        aux_manifest = PersistenceManager._read_optional_json(archive, "project/aux_files/manifest.json", [])
        for item in aux_manifest:
            record = {"name": item["name"], "kind": item["kind"], "content_hash": item.get("content_hash", "")}
            path = item.get("archive_path")
            if path and path.endswith(".parquet"):
                record["dataframe"] = PersistenceManager._read_df(archive, path)
            elif path:
                record["text"] = archive.read(path).decode("utf-8", errors="ignore")
            payload["aux_files"][item["aux_id"]] = record

        attachment_manifest = PersistenceManager._read_optional_json(archive, "project/chat_attachments/manifest.json", [])
        for item in attachment_manifest:
            attachment_id = item["attachment_id"]
            payload["chat_attachments"][attachment_id] = item
            path = item.get("archive_path")
            if path and path in archive.namelist():
                payload["chat_attachment_files"][attachment_id] = archive.read(path)

        feature_manifest = PersistenceManager._read_optional_json(archive, "project/script_feature_sets/manifest.json", [])
        for item in feature_manifest:
            feature_set_id = item["feature_set_id"]
            base = f"project/script_feature_sets/{feature_set_id}"
            metadata = PersistenceManager._read_optional_json(archive, f"{base}/metadata.json", {})
            code = archive.read(f"{base}/code.py").decode("utf-8") if f"{base}/code.py" in archive.namelist() else ""
            table = PersistenceManager._read_df(archive, f"{base}/table.parquet") if f"{base}/table.parquet" in archive.namelist() else pd.DataFrame()
            payload["script_feature_sets"][feature_set_id] = ScriptFeatureSet(
                feature_set_id=feature_set_id,
                name=metadata.get("name", item.get("name", feature_set_id)),
                description=metadata.get("description", ""),
                scope_region=metadata.get("scope_region", item.get("scope_region", "full")),
                code=code,
                table=table,
                summaries=metadata.get("summaries", []),
                created_at=metadata.get("created_at", item.get("created_at", "")),
                updated_at=metadata.get("updated_at", item.get("updated_at", "")),
                aux_dependencies=metadata.get("aux_dependencies", item.get("aux_dependencies", [])),
                dependency_status=metadata.get("dependency_status", item.get("dependency_status", "valid")),
            )

        if "project/last_report.html" in archive.namelist():
            payload["last_report_html"] = archive.read("project/last_report.html")
        return payload

    @staticmethod
    def _load_legacy_workspace(archive: zipfile.ZipFile) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"datasets": []}
        manifest = json.loads(archive.read("workspace/manifest.json").decode("utf-8"))
        payload["manifest"] = manifest
        payload["project_name"] = "Imported Legacy Workspace"
        payload["project_label"] = "Imported_Legacy_Workspace.smarteem"
        payload["frontend_state"] = {}
        payload["report_options"] = {}
        payload["batch_results"] = {}
        payload["stats_results"] = {}
        payload["pca_results"] = {}
        payload["parafac_results"] = {}
        payload["sv_results"] = {}
        payload["raw_files"] = {}
        payload["aux_files"] = {}
        for sample_id, meta in manifest["datasets"].items():
            base = f"workspace/datasets/{sample_id}"
            dataset = EEMDataset(
                sample_id=sample_id,
                source_name=meta["source_name"],
                instrument_type=meta["instrument_type"],
                format_id=meta["format_id"],
                full_data=PersistenceManager._read_df(archive, f"{base}/full_data.parquet"),
                full_mask=PersistenceManager._read_df(archive, f"{base}/full_mask.parquet").astype(bool),
                meta=meta.get("meta", {}),
                roi_bounds=tuple(meta["roi_bounds"]) if meta.get("roi_bounds") else None,
            )
            dataset.roi_data = PersistenceManager._read_optional_df(archive, f"{base}/roi_data.parquet")
            dataset.roi_mask = PersistenceManager._read_optional_df(archive, f"{base}/roi_mask.parquet")
            dataset.full_aligned = PersistenceManager._read_optional_df(archive, f"{base}/full_aligned.parquet")
            dataset.full_aligned_mask = PersistenceManager._read_optional_df(archive, f"{base}/full_aligned_mask.parquet")
            dataset.roi_aligned = PersistenceManager._read_optional_df(archive, f"{base}/roi_aligned.parquet")
            dataset.roi_aligned_mask = PersistenceManager._read_optional_df(archive, f"{base}/roi_aligned_mask.parquet")
            if meta.get("grid_audit"):
                dataset.grid_audit = GridAudit(**meta["grid_audit"])
            payload["datasets"].append(dataset)
        if "workspace/batch_results.parquet" in archive.namelist():
            payload["batch_results"]["full"] = PersistenceManager._read_df(archive, "workspace/batch_results.parquet")
        payload["chat_sessions"] = PersistenceManager._read_optional_json(archive, "workspace/chat_sessions.json", [])
        payload["active_chat_session_id"] = ""
        payload["chat_attachments"] = {}
        payload["chat_attachment_files"] = {}
        payload["processing"] = ProcessingConfig()
        payload["export_config"] = ExportConfig()
        payload["alignment_required"] = False
        payload["alignment_confirmed"] = True
        payload["alignment_profile"] = {"mode": "legacy_import"}
        payload["alignment_summary"] = {}
        payload["active_data_space"] = "raw"
        return payload

    @staticmethod
    def _make_manifest(payload: Dict[str, Any]) -> Dict[str, Any]:
        datasets = payload.get("datasets", [])
        raw_files = payload.get("raw_files", {})
        return {
            "project": {
                "schema_version": 1,
                "project_name": payload.get("project_name", "Untitled"),
                "project_label": payload.get("project_label", "Untitled.smarteem"),
                "last_saved_at": payload.get("last_saved_at"),
                "dataset_count": len(datasets),
            },
            "raw_files": [
                {
                    "name": name,
                    "archive_path": f"project/raw_files/{index:04d}_{PersistenceManager._safe_name(name)}",
                    "size_bytes": len(content),
                }
                for index, (name, content) in enumerate(raw_files.items(), start=1)
            ],
            "datasets": {dataset.sample_id: dataset.to_manifest() for dataset in datasets},
            "results": {
                "batch": sorted(list(payload.get("batch_results", {}).keys())),
                "statistics": sorted(list(payload.get("stats_results", {}).keys())),
                "pca": sorted(list(payload.get("pca_results", {}).keys())),
                "parafac": sorted(list(payload.get("parafac_results", {}).keys())),
                "stern_volmer": sorted(list(payload.get("sv_results", {}).keys())),
            },
        }

    @staticmethod
    def _safe_name(value: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._")
        return safe or "file.bin"

    @staticmethod
    def _write_df(archive: zipfile.ZipFile, path: str, df: pd.DataFrame) -> None:
        buffer = io.BytesIO()
        df.to_parquet(buffer, index=True)
        archive.writestr(path, buffer.getvalue())

    @staticmethod
    def _write_json(archive: zipfile.ZipFile, path: str, payload: Any) -> None:
        archive.writestr(path, json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"))

    @staticmethod
    def _read_df(archive: zipfile.ZipFile, path: str) -> pd.DataFrame:
        return pd.read_parquet(io.BytesIO(archive.read(path)))

    @staticmethod
    def _read_optional_df(archive: zipfile.ZipFile, path: str) -> Optional[pd.DataFrame]:
        return PersistenceManager._read_df(archive, path) if path in archive.namelist() else None

    @staticmethod
    def _read_optional_json(archive: zipfile.ZipFile, path: str, default: Any) -> Any:
        return json.loads(archive.read(path).decode("utf-8")) if path in archive.namelist() else default
