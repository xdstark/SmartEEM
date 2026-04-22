from __future__ import annotations

import copy
import io
import hashlib
import json
import logging
import mimetypes
import os
import tempfile
import threading
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from inspect import signature
from typing import Any, Callable, Dict, Optional

import numpy as np
import pandas as pd

from core.advanced_analysis import AdvancedAnalyzer
from core.analysis import Analyzer
from core.features import FeatureExtractor
from core.loader import EEMLoader, ParserError, UnknownFormatError
from core.models import (
    AIContextBlock,
    AlignmentConfig,
    AnalysisScope,
    ChatAttachment,
    ChatMessage,
    ChatSession,
    EEMDataset,
    ExportConfig,
    ProcessingConfig,
    ScriptFeatureSet,
)
from core.persistence import PersistenceManager
from core.preprocessing import Preprocessor
from core.report import ReportGenerator
from core.workflow import build_feature_table, build_ml_export_archive, extract_sample_id

logger = logging.getLogger(__name__)


def _sanitize_attachment_payload(item: Any) -> Any:
    if not isinstance(item, dict):
        return item
    payload = dict(item)
    payload.pop("storage_path", None)
    return payload


def _sanitize_frontend_state(frontend_state: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(frontend_state, dict):
        return {}
    sanitized = copy.deepcopy(frontend_state)
    chat_state = sanitized.get("chat")
    if isinstance(chat_state, dict):
        chat_state.pop("apiKey", None)
        attachments_by_session = chat_state.get("attachmentsBySession")
        if isinstance(attachments_by_session, dict):
            chat_state["attachmentsBySession"] = {
                str(session_id): [
                    _sanitize_attachment_payload(item)
                    for item in attachments
                    if isinstance(item, dict)
                ]
                for session_id, attachments in attachments_by_session.items()
                if isinstance(attachments, list)
            }
    return sanitized


@dataclass
class AuxFileRecord:
    aux_id: str
    name: str
    kind: str
    content_hash: str = ""
    dataframe: Optional[pd.DataFrame] = None
    text: Optional[str] = None

    def to_payload(self) -> Dict[str, Any]:
        payload = {"aux_id": self.aux_id, "name": self.name, "kind": self.kind, "content_hash": self.content_hash}
        if self.dataframe is not None:
            payload["preview"] = self.dataframe.head(20).to_dict(orient="records")
            payload["columns"] = self.dataframe.columns.tolist()
        if self.text is not None:
            payload["preview_text"] = self.text[:2000]
        return payload


@dataclass
class JobRecord:
    job_id: str
    job_type: str
    scope_region: Optional[str] = None
    status: str = "pending"
    progress: float = 0.0
    message: str = ""
    result: Any = None
    error: Optional[str] = None


@dataclass
class WorkspaceState:
    workspace_id: str = "default"
    project_name: str = "Untitled"
    project_label: str = "Untitled.smarteem"
    project_dirty: bool = False
    last_saved_at: Optional[str] = None
    uploaded_files: Dict[str, bytes] = field(default_factory=dict)
    datasets: list[EEMDataset] = field(default_factory=list)
    parser_messages: list[str] = field(default_factory=list)
    suffixes: list[str] = field(default_factory=lambda: ["PEM", "CEM", "EEM", "BEM", "RAM", "RAY", "ABS", "IFE"])
    processing: ProcessingConfig = field(default_factory=ProcessingConfig)
    export_config: ExportConfig = field(default_factory=ExportConfig)
    alignment_required: bool = False
    alignment_confirmed: bool = False
    alignment_profile: Dict[str, Any] = field(default_factory=dict)
    alignment_summary: Dict[str, Any] = field(default_factory=dict)
    active_data_space: str = "raw"
    batch_results: Dict[str, pd.DataFrame] = field(default_factory=dict)
    stats_results: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    pca_results: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    parafac_results: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    sv_results: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    labels_df: Optional[pd.DataFrame] = None
    sv_metadata_df: Optional[pd.DataFrame] = None
    aux_files: Dict[str, AuxFileRecord] = field(default_factory=dict)
    script_feature_sets: Dict[str, ScriptFeatureSet] = field(default_factory=dict)
    script_draft: Dict[str, Any] = field(default_factory=dict)
    script_selection_state: Dict[str, Any] = field(default_factory=dict)
    chat_sessions: Dict[str, ChatSession] = field(default_factory=dict)
    active_chat_session_id: str = ""
    chat_attachments: Dict[str, ChatAttachment] = field(default_factory=dict)
    frontend_state: Dict[str, Any] = field(default_factory=dict)
    report_options: Dict[str, Any] = field(default_factory=dict)
    last_report_html: Optional[bytes] = None


class JobManager:
    def __init__(self) -> None:
        self.executor = ThreadPoolExecutor(max_workers=4)
        self.jobs: Dict[str, JobRecord] = {}
        self.lock = threading.Lock()

    def create_job(self, job_type: str, func: Callable[..., Any], scope_region: Optional[str] = None, immediate: bool = False) -> JobRecord:
        record = JobRecord(job_id=str(uuid.uuid4()), job_type=job_type, scope_region=scope_region)
        with self.lock:
            self.jobs[record.job_id] = record

        def runner() -> None:
            record.status = "running"
            record.progress = 0.2
            def update_progress(progress: float, message: Optional[str] = None) -> None:
                record.progress = max(0.0, min(1.0, float(progress)))
                if message is not None:
                    record.message = message
            try:
                if len(signature(func).parameters) >= 1:
                    result = func(update_progress)
                else:
                    result = func()
                record.result = result
                record.progress = 1.0
                record.status = "completed"
            except Exception as exc:
                record.error = str(exc)
                record.message = str(exc)
                record.status = "failed"
                record.progress = 1.0

        if immediate:
            runner()
        else:
            self.executor.submit(runner)
        return record

    def get(self, job_id: str) -> JobRecord:
        if job_id not in self.jobs:
            raise KeyError(f"Unknown job: {job_id}")
        return self.jobs[job_id]


class WorkspaceService:
    def __init__(self) -> None:
        self.state = WorkspaceState()
        self.state_lock = threading.Lock()
        self.loader = EEMLoader()
        self.jobs = JobManager()
        _base = os.path.join(tempfile.gettempdir(), "smarteem")
        self.cache_dir = os.path.join(_base, "upload_cache")
        self.project_dir = os.path.join(_base, "projects")
        self.chat_attachment_dir = os.path.join(_base, "chat_attachments")
        os.makedirs(self.cache_dir, exist_ok=True)
        os.makedirs(self.project_dir, exist_ok=True)
        os.makedirs(self.chat_attachment_dir, exist_ok=True)
        self.ensure_chat_session()
        self._restore_uploaded_files_from_cache()

    def reset_results(self) -> None:
        self.state.batch_results.clear()
        self.state.stats_results.clear()
        self.state.pca_results.clear()
        self.state.parafac_results.clear()
        self.state.sv_results.clear()

    def mark_dirty(self) -> None:
        self.state.project_dirty = True

    def _now(self) -> str:
        return datetime.now().isoformat()

    def ensure_chat_session(self) -> ChatSession:
        if self.state.active_chat_session_id and self.state.active_chat_session_id in self.state.chat_sessions:
            return self.state.chat_sessions[self.state.active_chat_session_id]
        if self.state.chat_sessions:
            session = max(
                self.state.chat_sessions.values(),
                key=lambda item: item.last_active_at or item.updated_at or item.created_at or "",
            )
            self.state.active_chat_session_id = session.session_id
            return session
        now = self._now()
        session = ChatSession(
            session_id=str(uuid.uuid4()),
            title="New Chat",
            title_mode="auto_summary",
            created_at=now,
            updated_at=now,
            last_active_at=now,
        )
        self.state.chat_sessions[session.session_id] = session
        self.state.active_chat_session_id = session.session_id
        return session

    def list_chat_sessions(self) -> list[ChatSession]:
        self.ensure_chat_session()
        return sorted(
            self.state.chat_sessions.values(),
            key=lambda item: item.last_active_at or item.updated_at or item.created_at or "",
            reverse=True,
        )

    def get_chat_session(self, session_id: Optional[str] = None) -> ChatSession:
        if session_id and session_id in self.state.chat_sessions:
            self.state.active_chat_session_id = session_id
            return self.state.chat_sessions[session_id]
        return self.ensure_chat_session()

    def create_chat_session(self, title: str = "New Chat") -> ChatSession:
        now = self._now()
        session = ChatSession(
            session_id=str(uuid.uuid4()),
            title=title,
            title_mode="auto_summary",
            created_at=now,
            updated_at=now,
            last_active_at=now,
        )
        self.state.chat_sessions[session.session_id] = session
        self.state.active_chat_session_id = session.session_id
        self.mark_dirty()
        return session

    def update_chat_session(self, session_id: str, *, title: Optional[str] = None, selected_block_ids: Optional[list[str]] = None, web_enabled: Optional[bool] = None) -> ChatSession:
        session = self.get_chat_session(session_id)
        if title is not None:
            session.title = title.strip() or session.title
            session.title_mode = "manual"
        if selected_block_ids is not None:
            session.selected_block_ids = list(dict.fromkeys(selected_block_ids))
        if web_enabled is not None:
            session.web_enabled = bool(web_enabled)
        session.updated_at = self._now()
        session.last_active_at = session.updated_at
        self.mark_dirty()
        return session

    def duplicate_chat_session(self, session_id: str) -> ChatSession:
        source = self.get_chat_session(session_id)
        now = self._now()
        duplicated = ChatSession(
            session_id=str(uuid.uuid4()),
            title=f"{source.title} Copy",
            title_mode="manual",
            messages=[ChatMessage(**message.to_payload()) for message in source.messages],
            selected_block_ids=list(source.selected_block_ids),
            attachment_ids=[],
            web_enabled=source.web_enabled,
            created_at=now,
            updated_at=now,
            last_active_at=now,
        )
        self.state.chat_sessions[duplicated.session_id] = duplicated
        self.state.active_chat_session_id = duplicated.session_id
        self.mark_dirty()
        return duplicated

    def clear_chat_session(self, session_id: str) -> ChatSession:
        session = self.get_chat_session(session_id)
        session.messages = []
        session.updated_at = self._now()
        session.last_active_at = session.updated_at
        self.mark_dirty()
        return session

    def delete_chat_session(self, session_id: str) -> str:
        if session_id not in self.state.chat_sessions:
            raise KeyError("Unknown chat session.")
        session = self.state.chat_sessions.pop(session_id)
        for attachment_id in list(session.attachment_ids):
            self.delete_chat_attachment(attachment_id, mark_dirty=False)
        if self.state.active_chat_session_id == session_id:
            remaining = self.list_chat_sessions()
            if remaining:
                self.state.active_chat_session_id = remaining[0].session_id
            else:
                self.state.active_chat_session_id = ""
                self.ensure_chat_session()
        self.mark_dirty()
        return self.state.active_chat_session_id

    def _chat_attachment_path(self, attachment_id: str, name: str) -> str:
        safe_name = PathSafe.make_id(name)
        return os.path.join(self.chat_attachment_dir, f"{attachment_id}_{safe_name}")

    def list_chat_attachments(self, session_id: Optional[str] = None) -> list[ChatAttachment]:
        session = self.get_chat_session(session_id)
        return [self.state.chat_attachments[item] for item in session.attachment_ids if item in self.state.chat_attachments]

    @property
    def autosave_path(self) -> str:
        return os.path.join(self.project_dir, "recent_autosave.smarteem")

    def rebuild_datasets(self) -> None:
        parsed: list[EEMDataset] = []
        messages: list[str] = []
        for filename, payload in self.state.uploaded_files.items():
            sample_id = extract_sample_id(filename, self.state.suffixes)
            try:
                dataset = self.loader.load_bytes(filename, payload, sample_id)
                dataset = Preprocessor.process_dataset(dataset, self.state.processing)
                parsed.append(dataset)
                messages.append(f"{filename}: loaded as {dataset.format_id}")
            except UnknownFormatError as exc:
                messages.append(str(exc))
            except ParserError as exc:
                messages.append(str(exc))
            except Exception as exc:
                messages.append(f"{filename}: unexpected load failure: {exc}")
        self.state.datasets = parsed
        self.state.parser_messages = messages
        self.reset_results()
        self.audit_alignment()
        self.mark_dirty()

    def ensure_workspace_loaded(self) -> None:
        if self.state.datasets:
            return
        if self.state.uploaded_files:
            self.rebuild_datasets()
            return
        self._restore_uploaded_files_from_cache()

    def _cache_path(self, filename: str) -> str:
        safe_name = filename.replace("/", "_")
        return os.path.join(self.cache_dir, safe_name)

    def _restore_uploaded_files_from_cache(self) -> None:
        restored: Dict[str, bytes] = {}
        if not os.path.isdir(self.cache_dir):
            return
        for name in sorted(os.listdir(self.cache_dir)):
            path = os.path.join(self.cache_dir, name)
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as handle:
                restored[name] = handle.read()
        if restored:
            self.state.uploaded_files = restored
            self.rebuild_datasets()

    def add_uploaded_file(self, filename: str, payload: bytes) -> None:
        self.state.uploaded_files[filename] = payload
        with open(self._cache_path(filename), "wb") as handle:
            handle.write(payload)
        self.mark_dirty()

    def audit_alignment(self) -> Dict[str, Any]:
        datasets = self.state.datasets
        if not datasets:
            self.state.alignment_required = False
            self.state.alignment_confirmed = False
            self.state.active_data_space = "raw"
            self.state.alignment_summary = {"required": False, "reason": "No datasets loaded."}
            return self.state.alignment_summary

        reference = datasets[0]
        reference_ex = reference.full_data.columns.to_numpy(dtype=float)
        reference_em = reference.full_data.index.to_numpy(dtype=float)
        mismatches = []
        for dataset in datasets:
            ex = dataset.full_data.columns.to_numpy(dtype=float)
            em = dataset.full_data.index.to_numpy(dtype=float)
            if not (np.array_equal(ex, reference_ex) and np.array_equal(em, reference_em)):
                mismatches.append(
                    {
                        "sample_id": dataset.sample_id,
                        "ex_points": int(len(ex)),
                        "em_points": int(len(em)),
                        "ex_step": float(np.mean(np.diff(ex))) if len(ex) > 1 else 0.0,
                        "em_step": float(np.mean(np.diff(em))) if len(em) > 1 else 0.0,
                    }
                )
        required = bool(mismatches)
        self.state.alignment_required = required
        self.state.alignment_confirmed = not required
        self.state.active_data_space = "raw"
        self.state.alignment_summary = {
            "required": required,
            "recommended_mode": "interpolate_to_reference" if required else "not_required",
            "reference_sample_id": reference.sample_id,
            "mismatches": mismatches,
        }
        if not required:
            self._materialize_raw_as_active()
        return self.state.alignment_summary

    def confirm_alignment(self, mode: str, reference_sample_id: Optional[str] = None) -> Dict[str, Any]:
        if not self.state.datasets:
            raise ValueError("Load datasets before confirming alignment.")
        if not self.state.alignment_required:
            self.state.alignment_confirmed = True
            self.state.active_data_space = "raw"
            self.state.alignment_profile = {"mode": "not_required"}
            self._materialize_raw_as_active()
            return self.state.alignment_profile

        if mode not in {"strict_reject", "interpolate_to_reference", "common_intersection"}:
            raise ValueError("Unsupported alignment mode.")
        reference_sample_id = reference_sample_id or self.state.alignment_summary.get("reference_sample_id")
        if mode == "interpolate_to_reference":
            aligned = Preprocessor.align_datasets(
                self.state.datasets,
                AlignmentConfig(enabled=True, mode="interpolate_to_reference", interp_method="linear", keep_mask=True),
                reference_sample_id=reference_sample_id,
            )
            self.state.datasets = aligned
            self.state.active_data_space = "aligned"
        elif mode == "strict_reject":
            self._apply_strict_reject(reference_sample_id)
            self.state.active_data_space = "raw"
        else:
            self._apply_common_intersection()
            self.state.active_data_space = "aligned"

        self.state.alignment_confirmed = True
        self.state.alignment_profile = {
            "mode": mode,
            "reference_sample_id": reference_sample_id,
            "active_data_space": self.state.active_data_space,
        }
        self.reset_results()
        self.mark_dirty()
        return self.state.alignment_profile

    def _materialize_raw_as_active(self) -> None:
        for dataset in self.state.datasets:
            dataset.full_aligned = dataset.full_data.copy()
            dataset.full_aligned_mask = dataset.full_mask.copy()
            if dataset.roi_data is not None:
                dataset.roi_aligned = dataset.roi_data.copy()
                dataset.roi_aligned_mask = dataset.roi_mask.copy() if dataset.roi_mask is not None else None

    def _apply_strict_reject(self, reference_sample_id: Optional[str]) -> None:
        reference = next((dataset for dataset in self.state.datasets if dataset.sample_id == reference_sample_id), self.state.datasets[0])
        ref_ex = reference.full_data.columns.to_numpy(dtype=float)
        ref_em = reference.full_data.index.to_numpy(dtype=float)
        kept = []
        dropped = []
        for dataset in self.state.datasets:
            ex = dataset.full_data.columns.to_numpy(dtype=float)
            em = dataset.full_data.index.to_numpy(dtype=float)
            if np.array_equal(ex, ref_ex) and np.array_equal(em, ref_em):
                dataset.full_aligned = dataset.full_data.copy()
                dataset.full_aligned_mask = dataset.full_mask.copy()
                if dataset.roi_data is not None:
                    dataset.roi_aligned = dataset.roi_data.copy()
                    dataset.roi_aligned_mask = dataset.roi_mask.copy() if dataset.roi_mask is not None else None
                kept.append(dataset)
            else:
                dropped.append(dataset.sample_id)
        self.state.datasets = kept
        self.state.alignment_summary["dropped_samples"] = dropped

    def _apply_common_intersection(self) -> None:
        common_ex = None
        common_em = None
        for dataset in self.state.datasets:
            ex = pd.Index(dataset.full_data.columns)
            em = pd.Index(dataset.full_data.index)
            common_ex = ex if common_ex is None else common_ex.intersection(ex)
            common_em = em if common_em is None else common_em.intersection(em)
        if common_ex is None or common_em is None or len(common_ex) < 2 or len(common_em) < 2:
            raise ValueError("Common intersection alignment failed: insufficient overlapping grid.")
        common_ex = common_ex.sort_values()
        common_em = common_em.sort_values()
        for dataset in self.state.datasets:
            dataset.full_aligned = dataset.full_data.loc[common_em, common_ex].copy()
            dataset.full_aligned_mask = dataset.full_mask.loc[common_em, common_ex].copy()
            if dataset.roi_bounds is not None:
                ex_min, ex_max, em_min, em_max = dataset.roi_bounds
                roi = dataset.full_aligned.loc[
                    (dataset.full_aligned.index >= em_min) & (dataset.full_aligned.index <= em_max),
                    (dataset.full_aligned.columns >= ex_min) & (dataset.full_aligned.columns <= ex_max),
                ]
                dataset.roi_aligned = roi
                dataset.roi_aligned_mask = dataset.full_aligned_mask.loc[roi.index, roi.columns]

    def resolve_scope(self, region: str) -> AnalysisScope:
        if region not in {"full", "roi"}:
            raise ValueError("Scope region must be full or roi.")
        if region == "roi" and not self.state.processing.roi_enabled:
            region = "full"
        data_space = self.state.active_data_space if self.state.alignment_confirmed else "raw"
        return AnalysisScope(region, data_space)

    def resolve_scope_for_viewing(self, region: str) -> AnalysisScope:
        """Use aligned space only when every loaded dataset can provide that frame.

        After switching formats (e.g. CSV vs DAT) or before re-aligning, ``alignment_confirmed``
        may still request ``aligned`` while ``full_aligned`` is missing — visualization would
        otherwise raise. Fall back to raw for all samples in that case.
        """
        scope = self.resolve_scope(region)
        if scope.space != "aligned":
            return scope
        for dataset in self.state.datasets:
            try:
                dataset.get_scope_frame(scope)
            except ValueError:
                return AnalysisScope(scope.region, "raw")
        return scope

    def workspace_summary(self) -> Dict[str, Any]:
        self.ensure_workspace_loaded()
        return {
            "workspace_id": self.state.workspace_id,
            "project_name": self.state.project_name,
            "project_label": self.state.project_label,
            "project_dirty": self.state.project_dirty,
            "last_saved_at": self.state.last_saved_at,
            "autosave_available": os.path.exists(self.autosave_path),
            "dataset_count": len(self.state.datasets),
            "parser_messages": self.state.parser_messages,
            "alignment_required": self.state.alignment_required,
            "alignment_confirmed": self.state.alignment_confirmed,
            "alignment_profile": self.state.alignment_profile,
            "alignment_summary": self.state.alignment_summary,
            "active_data_space": self.state.active_data_space,
            "processing": {
                "clip_enabled": self.state.processing.clip_enabled,
                "clip_threshold": self.state.processing.clip_threshold,
                "roi_enabled": self.state.processing.roi_enabled,
                "roi_bounds": self.state.processing.roi_bounds,
            },
            "sample_ids": [dataset.sample_id for dataset in self.state.datasets],
            "uploaded_files": [
                {
                    "name": name,
                    "size_bytes": len(content),
                    "size_kb": round(len(content) / 1024, 2),
                }
                for name, content in self.state.uploaded_files.items()
            ],
        }

    def remove_uploaded_file(self, filename: str) -> None:
        if filename in self.state.uploaded_files:
            self.state.uploaded_files.pop(filename)
            cache_path = self._cache_path(filename)
            if os.path.exists(cache_path):
                os.remove(cache_path)
            self.rebuild_datasets()
            self.mark_dirty()

    def clear_uploaded_files(self) -> None:
        self.state.uploaded_files.clear()
        if os.path.isdir(self.cache_dir):
            for name in os.listdir(self.cache_dir):
                path = os.path.join(self.cache_dir, name)
                if os.path.isfile(path):
                    os.remove(path)
        self.state.datasets = []
        self.state.parser_messages = []
        self.state.alignment_required = False
        self.state.alignment_confirmed = False
        self.state.alignment_profile = {}
        self.state.alignment_summary = {}
        self.state.active_data_space = "raw"
        self.reset_results()
        self.state.aux_files.clear()
        self.state.script_feature_sets.clear()
        self.state.script_draft = {}
        self.state.script_selection_state = {}
        self.state.chat_sessions = {}
        self.state.active_chat_session_id = ""
        for attachment in list(self.state.chat_attachments.values()):
            if os.path.exists(attachment.storage_path):
                os.remove(attachment.storage_path)
        self.state.chat_attachments.clear()
        self.state.labels_df = None
        self.state.sv_metadata_df = None
        self.state.last_report_html = None
        self.ensure_chat_session()
        self.mark_dirty()

    def add_aux_file(self, name: str, content: bytes) -> AuxFileRecord:
        aux_id = PathSafe.make_id(name)
        content_hash = hashlib.sha256(content).hexdigest()
        lower = name.lower()
        if lower.endswith(".xlsx"):
            df = pd.read_excel(io.BytesIO(content))
            record = AuxFileRecord(aux_id=aux_id, name=name, kind="dataframe", content_hash=content_hash, dataframe=df)
        elif lower.endswith((".csv", ".txt", ".tsv")):
            if lower.endswith(".txt"):
                record = AuxFileRecord(aux_id=aux_id, name=name, kind="text", content_hash=content_hash, text=content.decode("utf-8", errors="ignore"))
            else:
                df = pd.read_csv(io.BytesIO(content))
                record = AuxFileRecord(aux_id=aux_id, name=name, kind="dataframe", content_hash=content_hash, dataframe=df)
        elif lower.endswith(".json"):
            record = AuxFileRecord(aux_id=aux_id, name=name, kind="text", content_hash=content_hash, text=content.decode("utf-8", errors="ignore"))
        else:
            record = AuxFileRecord(aux_id=aux_id, name=name, kind="binary", content_hash=content_hash, text=f"Binary file: {name}")
        self.state.aux_files[record.aux_id] = record
        self._refresh_script_feature_set_dependencies()
        self.mark_dirty()
        return record

    def add_chat_attachment(self, session_id: str, name: str, content: bytes, mime_type: Optional[str] = None) -> ChatAttachment:
        session = self.get_chat_session(session_id)
        attachment_id = str(uuid.uuid4())
        now = self._now()
        guessed_mime = mime_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
        content_hash = hashlib.sha256(content).hexdigest()
        storage_path = self._chat_attachment_path(attachment_id, name)
        with open(storage_path, "wb") as handle:
            handle.write(content)

        lower = name.lower()
        preview_rows: list[Dict[str, Any]] = []
        preview_columns: list[str] = []
        parsed_summary = f"Attachment: {name}"
        attachment_kind = "binary"
        try:
            if lower.endswith(".xlsx"):
                frame = pd.read_excel(io.BytesIO(content))
                preview_rows = frame.head(10).to_dict(orient="records")
                preview_columns = frame.columns.tolist()
                parsed_summary = f"Spreadsheet with {len(frame)} rows and {len(frame.columns)} columns."
                attachment_kind = "table"
            elif lower.endswith(".csv"):
                frame = pd.read_csv(io.BytesIO(content))
                preview_rows = frame.head(10).to_dict(orient="records")
                preview_columns = frame.columns.tolist()
                parsed_summary = f"CSV with {len(frame)} rows and {len(frame.columns)} columns."
                attachment_kind = "table"
            elif lower.endswith(".json"):
                text = content.decode("utf-8", errors="ignore")
                parsed = json.loads(text)
                if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
                    frame = pd.DataFrame(parsed)
                    preview_rows = frame.head(10).to_dict(orient="records")
                    preview_columns = frame.columns.tolist()
                    parsed_summary = f"JSON array with {len(frame)} records and {len(frame.columns)} fields."
                    attachment_kind = "table"
                else:
                    parsed_summary = f"JSON document with top-level type {type(parsed).__name__}."
                    attachment_kind = "text"
            elif lower.endswith((".txt", ".tsv")):
                text = content.decode("utf-8", errors="ignore")
                parsed_summary = f"Text document preview: {text[:240]}"
                attachment_kind = "text"
            elif lower.endswith(".pdf"):
                parsed_summary = "PDF document uploaded. Lightweight metadata available; content is attached for session-level reference."
                attachment_kind = "document"
            elif lower.endswith(".docx"):
                parsed_summary = "Word document uploaded. Lightweight metadata available; content is attached for session-level reference."
                attachment_kind = "document"
            elif lower.endswith((".png", ".jpg", ".jpeg")):
                parsed_summary = "Image uploaded for multimodal analysis."
                attachment_kind = "image"
        except Exception as exc:
            parsed_summary = f"Attachment parsed with limited metadata due to: {exc}"

        attachment = ChatAttachment(
            attachment_id=attachment_id,
            session_id=session.session_id,
            name=name,
            mime_type=guessed_mime,
            size=len(content),
            storage_path=storage_path,
            content_hash=content_hash,
            parsed_summary=parsed_summary,
            preview_rows=preview_rows,
            preview_columns=preview_columns,
            created_at=now,
            attachment_kind=attachment_kind,
        )
        self.state.chat_attachments[attachment_id] = attachment
        session.attachment_ids.append(attachment_id)
        session.updated_at = now
        session.last_active_at = now
        self.mark_dirty()
        return attachment

    def delete_chat_attachment(self, attachment_id: str, mark_dirty: bool = True) -> None:
        attachment = self.state.chat_attachments.pop(attachment_id, None)
        if attachment is None:
            return
        if os.path.exists(attachment.storage_path):
            os.remove(attachment.storage_path)
        for session in self.state.chat_sessions.values():
            if attachment_id in session.attachment_ids:
                session.attachment_ids = [item for item in session.attachment_ids if item != attachment_id]
        if mark_dirty:
            self.mark_dirty()

    def _block_excerpt(self, frame: Optional[pd.DataFrame], limit: int = 8) -> tuple[list[Dict[str, Any]], list[str]]:
        if frame is None or frame.empty:
            return [], []
        excerpt = frame.head(limit).copy()
        excerpt = excerpt.replace([np.inf, -np.inf], np.nan)
        excerpt = excerpt.where(pd.notna(excerpt), None)
        return excerpt.to_dict(orient="records"), excerpt.columns.tolist()

    def _block(self, *, block_id: str, block_type: str, source_module: str, title: str, scope_region: str, summary_text: str, frame: Optional[pd.DataFrame] = None, figure_refs: Optional[list[Dict[str, Any]]] = None, sample_ids: Optional[list[str]] = None) -> AIContextBlock:
        rows, columns = self._block_excerpt(frame)
        return AIContextBlock(
            block_id=block_id,
            block_type=block_type,
            source_module=source_module,
            title=title,
            scope_region=scope_region,
            summary_text=summary_text,
            table_excerpt=rows,
            table_columns=columns,
            figure_refs=figure_refs or [],
            sample_ids=sample_ids or [],
            created_at=self._now(),
        )

    def list_chat_context_blocks(self) -> list[AIContextBlock]:
        blocks: list[AIContextBlock] = []
        for scope_region, frame in self.state.batch_results.items():
            try:
                numeric = frame.select_dtypes(include="number") if isinstance(frame, pd.DataFrame) else pd.DataFrame()
                summary = f"Feature Calculation for {scope_region}: {len(frame)} samples, {len(frame.columns)} columns."
                if not numeric.empty:
                    summary += f" Numeric variables: {', '.join(str(c) for c in numeric.columns[:6])}."
                sample_ids = frame["SampleID"].astype(str).tolist() if isinstance(frame, pd.DataFrame) and "SampleID" in frame.columns else []
                blocks.append(
                    self._block(
                        block_id=f"feature_calculation:{scope_region}",
                        block_type="analysis_result",
                        source_module="Feature Calculation",
                        title=f"Feature Calculation ({scope_region})",
                        scope_region=scope_region,
                        summary_text=summary,
                        frame=frame,
                        sample_ids=sample_ids,
                    )
                )
            except Exception as exc:
                logger.warning("context block feature_calculation:%s skipped: %s", scope_region, exc)
        for scope_region, result in self.state.stats_results.items():
            try:
                corr = result.get("correlation")
                summary = f"Correlation & Clustering for {scope_region}: mode={result.get('mode')}, method={result.get('method')}, metric={result.get('metric')}."
                cframe = None
                if isinstance(corr, pd.DataFrame) and not corr.empty:
                    cframe = corr.reset_index(names="Variable")
                blocks.append(
                    self._block(
                        block_id=f"correlation_clustering:{scope_region}",
                        block_type="analysis_result",
                        source_module="Correlation & Clustering",
                        title=f"Correlation & Clustering ({scope_region})",
                        scope_region=scope_region,
                        summary_text=summary,
                        frame=cframe,
                    )
                )
            except Exception as exc:
                logger.warning("context block correlation_clustering:%s skipped: %s", scope_region, exc)
        for scope_region, result in self.state.pca_results.items():
            try:
                scores = result.get("scores")
                ratios_raw = result.get("explained_variance_ratio")
                ratios = [] if ratios_raw is None else np.asarray(ratios_raw, dtype=float).tolist()
                summary = f"PCA for {scope_region}: components={len(ratios)}, explained variance={np.round(np.asarray(ratios[:3], dtype=float), 4).tolist()}."
                pca_frame = None
                sample_ids: list[str] = []
                if isinstance(scores, pd.DataFrame) and not scores.empty:
                    pca_frame = scores.reset_index(names="SampleID")
                    sample_ids = list(scores.index.astype(str))
                blocks.append(
                    self._block(
                        block_id=f"pca:{scope_region}",
                        block_type="analysis_result",
                        source_module="PCA",
                        title=f"PCA ({scope_region})",
                        scope_region=scope_region,
                        summary_text=summary,
                        frame=pca_frame,
                        sample_ids=sample_ids,
                    )
                )
            except Exception as exc:
                logger.warning("context block pca:%s skipped: %s", scope_region, exc)
        for scope_region, result in self.state.parafac_results.items():
            try:
                scores = result.get("A_scores")
                r2_raw = result.get("r2")
                sh_raw = result.get("split_half_consistency")
                r2_txt = "N/A"
                if r2_raw is not None:
                    try:
                        r2_txt = str(round(float(r2_raw), 4))
                    except (TypeError, ValueError):
                        r2_txt = str(r2_raw)
                sh_txt = "N/A"
                if sh_raw is not None:
                    try:
                        sh_txt = str(round(float(sh_raw), 4))
                    except (TypeError, ValueError):
                        sh_txt = str(sh_raw)
                summary = (
                    f"PARAFAC for {scope_region}: rank={result.get('rank')}, "
                    f"R2={r2_txt}, split-half={sh_txt}."
                )
                pf_frame = None
                sample_ids: list[str] = []
                if isinstance(scores, pd.DataFrame) and not scores.empty:
                    pf_frame = scores.reset_index(names="SampleID")
                    sample_ids = list(scores.index.astype(str))
                blocks.append(
                    self._block(
                        block_id=f"parafac:{scope_region}",
                        block_type="analysis_result",
                        source_module="PARAFAC",
                        title=f"PARAFAC ({scope_region})",
                        scope_region=scope_region,
                        summary_text=summary,
                        frame=pf_frame,
                        sample_ids=sample_ids,
                    )
                )
            except Exception as exc:
                logger.warning("context block parafac:%s skipped: %s", scope_region, exc)
        for scope_region, result in self.state.sv_results.items():
            try:
                comparison = result.get("ModelComparison")
                best_model = result.get("BestModel", {})
                summary = f"Stern-Volmer for {scope_region}: best model={best_model.get('Model', 'N/A')}."
                blocks.append(
                    self._block(
                        block_id=f"stern_volmer:{scope_region}",
                        block_type="analysis_result",
                        source_module="Stern-Volmer",
                        title=f"Stern-Volmer ({scope_region})",
                        scope_region=scope_region,
                        summary_text=summary,
                        frame=comparison,
                    )
                )
            except Exception as exc:
                logger.warning("context block stern_volmer:%s skipped: %s", scope_region, exc)
        for feature_set in self.list_script_feature_sets():
            try:
                summary = (
                    f"Saved Script Feature Set '{feature_set.name}' on {feature_set.scope_region}: "
                    f"{feature_set.row_count} rows, {len(feature_set.column_schema)} columns, "
                    f"coverage={feature_set.sample_coverage}, dependency_status={feature_set.dependency_status}."
                )
                blocks.append(
                    self._block(
                        block_id=f"script_feature_set:{feature_set.feature_set_id}",
                        block_type="analysis_result",
                        source_module="Saved Script Feature Set",
                        title=f"{feature_set.name} ({feature_set.scope_region})",
                        scope_region=feature_set.scope_region,
                        summary_text=summary,
                        frame=feature_set.table,
                        sample_ids=feature_set.table["SampleID"].astype(str).tolist() if "SampleID" in feature_set.table.columns else [],
                    )
                )
            except Exception as exc:
                logger.warning("context block script_feature_set skipped: %s", exc)
        return blocks

    def _context_block_map(self) -> Dict[str, AIContextBlock]:
        return {block.block_id: block for block in self.list_chat_context_blocks()}

    def build_selected_context_blocks(self, block_ids: list[str], transient_blocks: Optional[list[Dict[str, Any]]] = None) -> list[AIContextBlock]:
        available = self._context_block_map()
        blocks = [available[block_id] for block_id in block_ids if block_id in available]
        for item in transient_blocks or []:
            blocks.append(
                AIContextBlock(
                    block_id=str(item.get("block_id", f"transient:{uuid.uuid4()}")),
                    block_type=str(item.get("block_type", "analysis_result")),
                    source_module=str(item.get("source_module", "Visualization")),
                    title=str(item.get("title", "Transient Context")),
                    scope_region=str(item.get("scope_region", "full")),
                    summary_text=str(item.get("summary_text", "")),
                    table_excerpt=item.get("table_excerpt", []),
                    table_columns=item.get("table_columns", []),
                    figure_refs=item.get("figure_refs", []),
                    sample_ids=item.get("sample_ids", []),
                    created_at=self._now(),
                )
            )
        return blocks

    def register_chat_exchange(
        self,
        session_id: str,
        user_message: str,
        assistant_message: str,
        evidence_cards: list[Dict[str, Any]],
        selected_block_ids: list[str],
        attachment_ids: list[str],
        web_enabled: bool,
    ) -> ChatSession:
        session = self.get_chat_session(session_id)
        now = self._now()
        session.selected_block_ids = list(dict.fromkeys(selected_block_ids))
        session.attachment_ids = [item for item in attachment_ids if item in self.state.chat_attachments]
        session.web_enabled = bool(web_enabled)
        session.messages.append(ChatMessage(role="user", content=user_message, created_at=now))
        session.messages.append(ChatMessage(role="assistant", content=assistant_message, created_at=now, evidence_cards=evidence_cards))
        if session.title_mode == "auto_summary" and (session.title == "New Chat" or session.title.startswith("New Chat")):
            title = user_message.strip().replace("\n", " ")
            session.title = title[:48] if title else "New Chat"
        session.updated_at = now
        session.last_active_at = now
        self.state.active_chat_session_id = session.session_id
        self.mark_dirty()
        return session

    def make_script_context(self, scope_region: str, aux_file_ids: Optional[list[str]] = None) -> Dict[str, Any]:
        allowed = set(aux_file_ids or self.state.aux_files.keys())
        return {
            "scope_region": scope_region,
            "data_space": self.state.active_data_space,
            "aux_files": {
                aux_id: {
                    "name": record.name,
                    "kind": record.kind,
                    "dataframe": record.dataframe,
                    "text": record.text,
                }
                for aux_id, record in self.state.aux_files.items()
                if aux_id in allowed
            },
            "batch_results": self.state.batch_results,
            "metadata": {
                "sample_ids": [dataset.sample_id for dataset in self.state.datasets],
                "parser_messages": self.state.parser_messages,
            },
        }

    def _feature_set_dependencies(self, aux_file_ids: Optional[list[str]] = None) -> list[Dict[str, Any]]:
        dependencies = []
        for aux_id in aux_file_ids or []:
            record = self.state.aux_files.get(aux_id)
            if record is None:
                dependencies.append({"aux_id": aux_id, "name": aux_id, "content_hash": "", "status": "missing_dependency"})
            else:
                dependencies.append({"aux_id": aux_id, "name": record.name, "content_hash": record.content_hash, "status": "valid"})
        return dependencies

    def _compute_dependency_status(self, dependencies: list[Dict[str, Any]]) -> str:
        changed = False
        for dependency in dependencies:
            record = self.state.aux_files.get(dependency["aux_id"])
            if record is None:
                return "missing_dependency"
            if dependency.get("content_hash") and dependency.get("content_hash") != record.content_hash:
                changed = True
        return "dependency_changed" if changed else "valid"

    def _refresh_script_feature_set_dependencies(self) -> None:
        for feature_set in self.state.script_feature_sets.values():
            feature_set.dependency_status = self._compute_dependency_status(feature_set.aux_dependencies)

    def list_script_feature_sets(self) -> list[ScriptFeatureSet]:
        self._refresh_script_feature_set_dependencies()
        return sorted(self.state.script_feature_sets.values(), key=lambda item: (item.updated_at or item.created_at, item.name))

    def save_script_feature_set(
        self,
        *,
        name: str,
        description: str,
        scope_region: str,
        code: str,
        table: pd.DataFrame,
        summaries: list[str],
        aux_file_ids: Optional[list[str]] = None,
        feature_set_id: Optional[str] = None,
        duplicate: bool = False,
    ) -> ScriptFeatureSet:
        now = datetime.now().isoformat()
        feature_set = self.state.script_feature_sets.get(feature_set_id) if feature_set_id and not duplicate else None
        created_at = feature_set.created_at if feature_set else now
        new_id = feature_set.feature_set_id if feature_set else (feature_set_id if feature_set_id and duplicate else str(uuid.uuid4()))
        dependencies = self._feature_set_dependencies(aux_file_ids)
        feature_set = ScriptFeatureSet(
            feature_set_id=new_id,
            name=name.strip() or "Untitled Feature Set",
            description=description.strip(),
            scope_region=scope_region,
            code=code,
            table=table.copy(),
            summaries=list(summaries or []),
            created_at=created_at,
            updated_at=now,
            aux_dependencies=dependencies,
            dependency_status=self._compute_dependency_status(dependencies),
        )
        self.state.script_feature_sets[feature_set.feature_set_id] = feature_set
        self.mark_dirty()
        return feature_set

    def delete_script_feature_set(self, feature_set_id: str) -> None:
        if feature_set_id in self.state.script_feature_sets:
            self.state.script_feature_sets.pop(feature_set_id)
            self.mark_dirty()

    def _validate_script_feature_table(self, table: pd.DataFrame) -> None:
        if "SampleID" not in table.columns:
            raise ValueError("Script feature set must include a SampleID column.")
        sample_ids = table["SampleID"].dropna().astype(str)
        if sample_ids.duplicated().any():
            raise ValueError("Script feature set must contain at most one row per SampleID.")

    def compare_datasets(self, sample_ids: list[str], scope_region: str, include_sfs: bool = False, delta_lambda: float = 60.0) -> Dict[str, Any]:
        if len(sample_ids) < 1:
            raise ValueError("At least one sample must be selected.")
        scope = self.resolve_scope_for_viewing(scope_region)
        selected = [dataset for dataset in self.state.datasets if dataset.sample_id in sample_ids]
        payload = {
            "scope": scope.value,
            "scope_region": scope.region,
            "data_space": scope.space,
            "samples": [],
            "features": [],
        }
        for dataset in selected:
            frame = dataset.get_scope_frame(scope)
            try:
                features = {**FeatureExtractor.calculate_indices(frame), **FeatureExtractor.calculate_peaks(frame)}
            except Exception as exc:
                features = {"FeatureError": str(exc)}
            sample_payload = {
                "sample_id": dataset.sample_id,
                "frame": frame,
                "features": features,
            }
            if include_sfs:
                sample_payload["sfs"] = FeatureExtractor.get_sfs(frame, delta_lambda)
            payload["samples"].append(sample_payload)
            payload["features"].append({"SampleID": dataset.sample_id, **features})
        if len(selected) == 2:
            first = selected[0].get_scope_frame(scope)
            second = selected[1].get_scope_frame(scope)
            payload["difference"] = second - first
            payload["relative_difference"] = (second - first) / first.replace(0, np.nan)
        return payload

    def save_workspace(self) -> bytes:
        payload = self._project_payload()
        return PersistenceManager.save_workspace(payload)

    def load_workspace(self, payload: bytes) -> None:
        loaded = PersistenceManager.load_workspace(payload)
        self._apply_loaded_workspace(loaded)

    def _project_payload(self) -> Dict[str, Any]:
        chat_attachment_files = {}
        for attachment in self.state.chat_attachments.values():
            if attachment.storage_path and os.path.exists(attachment.storage_path):
                with open(attachment.storage_path, "rb") as handle:
                    chat_attachment_files[attachment.attachment_id] = handle.read()
        return {
            "project_name": self.state.project_name,
            "project_label": self.state.project_label,
            "last_saved_at": self.state.last_saved_at,
            "raw_files": self.state.uploaded_files,
            "datasets": self.state.datasets,
            "processing": {
                "clip_enabled": self.state.processing.clip_enabled,
                "clip_threshold": self.state.processing.clip_threshold,
                "roi_enabled": self.state.processing.roi_enabled,
                "roi_bounds": self.state.processing.roi_bounds,
            },
            "export_config": {
                "include_features": self.state.export_config.include_features,
                "include_unfolded": self.state.export_config.include_unfolded,
                "include_tensor": self.state.export_config.include_tensor,
                "include_labels": self.state.export_config.include_labels,
            },
            "alignment_required": self.state.alignment_required,
            "alignment_confirmed": self.state.alignment_confirmed,
            "alignment_profile": self.state.alignment_profile,
            "alignment_summary": self.state.alignment_summary,
            "active_data_space": self.state.active_data_space,
            "batch_results": self.state.batch_results,
            "stats_results": self.state.stats_results,
            "pca_results": self.state.pca_results,
            "parafac_results": self.state.parafac_results,
            "sv_results": self.state.sv_results,
            "labels_df": self.state.labels_df,
            "sv_metadata_df": self.state.sv_metadata_df,
            "aux_files": {
                aux_id: {
                    "name": record.name,
                    "kind": record.kind,
                    "content_hash": record.content_hash,
                    "dataframe": record.dataframe,
                    "text": record.text,
                }
                for aux_id, record in self.state.aux_files.items()
            },
            "script_feature_sets": self.state.script_feature_sets,
            "script_draft": self.state.script_draft,
            "script_selection_state": self.state.script_selection_state,
            "chat_sessions": [session.to_payload() for session in self.list_chat_sessions()],
            "active_chat_session_id": self.state.active_chat_session_id,
            "chat_attachments": {attachment.attachment_id: attachment.to_payload() for attachment in self.state.chat_attachments.values()},
            "chat_attachment_files": chat_attachment_files,
            "frontend_state": self.state.frontend_state,
            "report_options": self.state.report_options,
            "last_report_html": self.state.last_report_html,
        }

    def _set_frontend_state(self, frontend_state: Optional[Dict[str, Any]]) -> None:
        sanitized = _sanitize_frontend_state(frontend_state)
        self.state.frontend_state = sanitized
        self.state.script_draft = sanitized.get("script", {}).get("draft", self.state.script_draft)
        self.state.script_selection_state = sanitized.get("script", {}).get("selection", self.state.script_selection_state)
        self.state.report_options = sanitized.get("report", self.state.report_options)

    def update_chat_frontend_state(self, chat_state: Optional[Dict[str, Any]]) -> None:
        frontend_state = _sanitize_frontend_state(self.state.frontend_state)
        frontend_state["chat"] = _sanitize_frontend_state({"chat": chat_state}).get("chat", {})
        self.state.frontend_state = frontend_state

    def _apply_loaded_workspace(self, loaded: Dict[str, Any]) -> None:
        self.state.project_name = loaded.get("project_name", "Untitled")
        self.state.project_label = loaded.get("project_label", f"{self.state.project_name}.smarteem")
        self.state.last_saved_at = loaded.get("last_saved_at")
        self.state.project_dirty = False
        self.state.uploaded_files = loaded.get("raw_files", {})
        self.state.datasets = loaded.get("datasets", [])
        self.state.processing = loaded.get("processing", ProcessingConfig())
        self.state.export_config = loaded.get("export_config", ExportConfig())
        self.state.alignment_required = bool(loaded.get("alignment_required", False))
        self.state.alignment_confirmed = bool(loaded.get("alignment_confirmed", False))
        self.state.alignment_profile = loaded.get("alignment_profile", {})
        self.state.alignment_summary = loaded.get("alignment_summary", {})
        self.state.active_data_space = loaded.get("active_data_space", "raw")
        self.state.batch_results = loaded.get("batch_results", {})
        self.state.stats_results = loaded.get("stats_results", {})
        self.state.pca_results = loaded.get("pca_results", {})
        self.state.parafac_results = loaded.get("parafac_results", {})
        self.state.sv_results = loaded.get("sv_results", {})
        self.state.labels_df = loaded.get("labels_df")
        self.state.sv_metadata_df = loaded.get("sv_metadata_df")
        self.state.chat_sessions = {}
        for item in loaded.get("chat_sessions", []):
            messages = [
                ChatMessage(
                    role=message.get("role", "assistant"),
                    content=message.get("content", ""),
                    created_at=message.get("created_at", ""),
                    evidence_cards=message.get("evidence_cards", []),
                )
                for message in item.get("messages", [])
            ]
            session = ChatSession(
                session_id=item.get("session_id") or item.get("id") or str(uuid.uuid4()),
                title=item.get("title", "New Chat"),
                title_mode=item.get("title_mode", "auto_summary"),
                messages=messages,
                selected_block_ids=item.get("selected_block_ids", []),
                attachment_ids=item.get("attachment_ids", []),
                web_enabled=bool(item.get("web_enabled", False)),
                created_at=item.get("created_at", ""),
                updated_at=item.get("updated_at", ""),
                last_active_at=item.get("last_active_at", ""),
            )
            self.state.chat_sessions[session.session_id] = session
        self.state.active_chat_session_id = loaded.get("active_chat_session_id", "")
        self.state.frontend_state = _sanitize_frontend_state(loaded.get("frontend_state", {}))
        script_frontend = self.state.frontend_state.get("script", {})
        self.state.script_draft = loaded.get("script_draft", script_frontend.get("draft", {}))
        self.state.script_selection_state = loaded.get("script_selection_state", script_frontend.get("selection", {}))
        self.state.report_options = loaded.get("report_options", {})
        self.state.last_report_html = loaded.get("last_report_html")
        self.state.aux_files = {}
        for aux_id, record in loaded.get("aux_files", {}).items():
            self.state.aux_files[aux_id] = AuxFileRecord(
                aux_id=aux_id,
                name=record.get("name", aux_id),
                kind=record.get("kind", "binary"),
                content_hash=record.get("content_hash", ""),
                dataframe=record.get("dataframe"),
                text=record.get("text"),
            )
        self.state.script_feature_sets = loaded.get("script_feature_sets", {})
        self._refresh_script_feature_set_dependencies()
        self.state.chat_attachments = {}
        for name in os.listdir(self.chat_attachment_dir):
            path = os.path.join(self.chat_attachment_dir, name)
            if os.path.isfile(path):
                os.remove(path)
        for attachment_id, item in loaded.get("chat_attachments", {}).items():
            storage_path = self._chat_attachment_path(attachment_id, item.get("name", attachment_id))
            content = loaded.get("chat_attachment_files", {}).get(attachment_id)
            if content is not None:
                with open(storage_path, "wb") as handle:
                    handle.write(content)
            attachment = ChatAttachment(
                attachment_id=attachment_id,
                session_id=item.get("session_id", ""),
                name=item.get("name", attachment_id),
                mime_type=item.get("mime_type", "application/octet-stream"),
                size=int(item.get("size", 0)),
                storage_path=storage_path,
                content_hash=item.get("content_hash", ""),
                parsed_summary=item.get("parsed_summary", ""),
                preview_rows=item.get("preview_rows", []),
                preview_columns=item.get("preview_columns", []),
                created_at=item.get("created_at", ""),
                attachment_kind=item.get("attachment_kind", "binary"),
            )
            self.state.chat_attachments[attachment_id] = attachment
        self.ensure_chat_session()
        if os.path.isdir(self.cache_dir):
            for name in os.listdir(self.cache_dir):
                path = os.path.join(self.cache_dir, name)
                if os.path.isfile(path):
                    os.remove(path)
        for filename, payload in self.state.uploaded_files.items():
            with open(self._cache_path(filename), "wb") as handle:
                handle.write(payload)

    def save_project_bytes(self, project_name: Optional[str] = None, frontend_state: Optional[Dict[str, Any]] = None) -> bytes:
        if project_name:
            clean = project_name.strip()
            if clean:
                self.state.project_name = clean.replace(".smarteem", "")
        self.state.project_label = f"{self.state.project_name}.smarteem"
        if frontend_state is not None:
            self._set_frontend_state(frontend_state)
        self.state.last_saved_at = datetime.now().isoformat()
        project_bytes = PersistenceManager.save_workspace(self._project_payload())
        self.state.project_dirty = False
        return project_bytes

    def autosave_project(self, frontend_state: Optional[Dict[str, Any]] = None) -> None:
        if frontend_state is not None:
            self._set_frontend_state(frontend_state)
        buffer = PersistenceManager.save_workspace(self._project_payload())
        with open(self.autosave_path, "wb") as handle:
            handle.write(buffer)

    def restore_last_project(self) -> Dict[str, Any]:
        if not os.path.exists(self.autosave_path):
            raise FileNotFoundError("No autosave is available.")
        with open(self.autosave_path, "rb") as handle:
            payload = handle.read()
        loaded = PersistenceManager.load_workspace(payload)
        self._apply_loaded_workspace(loaded)
        return loaded

    def new_project(self) -> None:
        self.state = WorkspaceState()
        os.makedirs(self.cache_dir, exist_ok=True)
        os.makedirs(self.chat_attachment_dir, exist_ok=True)
        for name in os.listdir(self.cache_dir):
            path = os.path.join(self.cache_dir, name)
            if os.path.isfile(path):
                os.remove(path)
        for name in os.listdir(self.chat_attachment_dir):
            path = os.path.join(self.chat_attachment_dir, name)
            if os.path.isfile(path):
                os.remove(path)
        if os.path.exists(self.autosave_path):
            os.remove(self.autosave_path)
        self.ensure_chat_session()

    def create_batch_job(self, scope_region: str, fri_regions: Optional[Dict[str, Any]] = None) -> JobRecord:
        def job() -> Dict[str, Any]:
            self.ensure_workspace_loaded()
            if not self.state.datasets:
                raise ValueError("No datasets loaded.")
            scope = self.resolve_scope(scope_region)
            df = build_feature_table(self.state.datasets, scope, include_indices=True, include_fri=True, fri_regions=fri_regions)
            self.state.batch_results[scope_region] = df
            self.mark_dirty()
            return {"scope_region": scope_region, "table": df}
        return self.jobs.create_job("batch", job, scope_region=scope_region, immediate=True)

    def create_stats_job(self, scope_region: str, mode: str, method: str, metric: str, scaling: str = "autoscale") -> JobRecord:
        def job() -> Dict[str, Any]:
            scope = self.resolve_scope(scope_region)
            batch_df = self.state.batch_results.get(scope_region)
            if batch_df is None:
                batch_df = build_feature_table(self.state.datasets, scope)
                self.state.batch_results[scope_region] = batch_df
            pf_scores = self.state.parafac_results.get(scope_region, {}).get("A_scores")
            corr = AdvancedAnalyzer.calculate_correlations(batch_df, pf_scores)
            feature_frame = None
            if "SampleID" in batch_df.columns:
                feature_frame = batch_df.set_index("SampleID").select_dtypes(include="number")
            else:
                feature_frame = batch_df.select_dtypes(include="number")
            feature_frame = feature_frame.replace([np.inf, -np.inf], np.nan)
            feature_frame = feature_frame.dropna(axis=1, how="all")
            feature_frame = feature_frame.apply(lambda column: column.fillna(column.median()) if column.notna().any() else column.fillna(0.0))
            feature_frame = feature_frame.fillna(0.0)
            if feature_frame.empty:
                raise ValueError("Feature-based HCA has no finite numeric variables after cleaning.")

            hca = AdvancedAnalyzer.perform_hca(
                self.state.datasets,
                scope,
                mode=mode,
                features_df=feature_frame,
                method=method,
                metric=metric,
                scaling=scaling,
            )
            self.state.stats_results[scope_region] = {
                "correlation": corr,
                "hca": hca,
                "mode": mode,
                "method": method,
                "metric": metric,
                "scaling": hca.get("scaling", scaling if mode == "feature" else "none"),
            }
            self.mark_dirty()
            return self.state.stats_results[scope_region]
        return self.jobs.create_job("statistics", job, scope_region=scope_region, immediate=True)

    def create_pca_job(self, scope_region: str, n_components: int, scaling: str, mode: str = "spectral") -> JobRecord:
        def job() -> Dict[str, Any]:
            scope = self.resolve_scope(scope_region)
            if mode == "feature":
                batch_df = self.state.batch_results.get(scope_region)
                if batch_df is None:
                    batch_df = build_feature_table(self.state.datasets, scope)
                    self.state.batch_results[scope_region] = batch_df
                feature_frame = batch_df.select_dtypes(include=["number"]).copy()
                if "SampleID" in batch_df.columns:
                    feature_frame.index = batch_df["SampleID"].astype(str).str.strip()
                else:
                    feature_frame.index = feature_frame.index.astype(str).str.strip()
                feature_frame = feature_frame.replace([np.inf, -np.inf], np.nan)
                parafac_result = self.state.parafac_results.get(scope_region)
                if parafac_result and "A_scores" in parafac_result:
                    a_scores = parafac_result["A_scores"]
                    if isinstance(a_scores, pd.DataFrame) and not a_scores.empty:
                        a_scores = a_scores.copy()
                        a_scores.index = a_scores.index.astype(str).str.strip()
                        feature_frame = feature_frame.join(a_scores, how="left")
                feature_frame = feature_frame.dropna(axis=1, how="all")
                feature_frame = feature_frame.apply(
                    lambda column: column.fillna(column.median()) if column.notna().any() else column.fillna(0.0)
                )
                feature_frame = feature_frame.fillna(0.0)
                result = AdvancedAnalyzer.perform_feature_pca(feature_frame, n_components=n_components, scaling=scaling)
            else:
                result = AdvancedAnalyzer.perform_pca(self.state.datasets, scope, n_components=n_components, scaling=scaling)
            self.state.pca_results[scope_region] = result
            self.mark_dirty()
            return result
        return self.jobs.create_job("pca", job, scope_region=scope_region, immediate=True)

    def create_parafac_job(
        self,
        scope_region: str,
        rank: int,
        n_starts: int,
        split_half_repeats: int,
        random_state: int = 42,
        *,
        auto_rank: bool = False,
        rank_min: int = 2,
        rank_max: int = 7,
        corcondia_threshold_pct: float = 40.0,
    ) -> JobRecord:
        def job(update_progress: Callable[[float, Optional[str]], None]) -> Dict[str, Any]:
            scope = self.resolve_scope(scope_region)
            update_progress(0.05, "Stacking selected EEM tensor for PARAFAC.")
            with self.state_lock:
                datasets_snapshot = list(self.state.datasets)
            n_samples = len(datasets_snapshot)
            if n_samples < 3:
                raise ValueError("PARAFAC requires at least three samples.")

            chosen_rank = int(rank)
            scan_df: Optional[pd.DataFrame] = None
            selection_note = ""

            if auto_rank:
                r_low = max(2, int(rank_min))
                r_high = min(int(rank_max), 7, n_samples - 1)
                if r_low > r_high:
                    raise ValueError(
                        f"Invalid rank scan range [{r_low}, {r_high}] for {n_samples} samples "
                        f"(need rank < sample count and rank_min ≤ rank_max)."
                    )
                n_scan = max(1, min(int(n_starts), 3))
                rank_list = list(range(r_low, r_high + 1))
                scan_rows: list[Dict[str, Any]] = []
                for i, r in enumerate(rank_list):
                    update_progress(
                        0.08 + 0.32 * (i + 1) / max(len(rank_list), 1),
                        f"CORCONDIA scan: rank {r} / {r_high}",
                    )
                    row: Dict[str, Any] = {"rank": r, "corcondia_pct": np.nan, "r2": np.nan}
                    try:
                        res_s = AdvancedAnalyzer.perform_parafac(
                            datasets_snapshot,
                            scope,
                            rank=r,
                            n_starts=n_scan,
                            random_state=random_state,
                            split_half_repeats=0,
                            progress_callback=None,
                        )
                        cc = res_s.get("corcondia")
                        row["corcondia_pct"] = float(cc) if cc is not None and np.isfinite(cc) else np.nan
                        row["r2"] = float(res_s["r2"]) if np.isfinite(res_s["r2"]) else np.nan
                    except Exception as exc:
                        row["error"] = str(exc)
                    scan_rows.append(row)
                scan_df = pd.DataFrame(scan_rows)

                picked: Optional[int] = None
                for r in range(r_high, r_low - 1, -1):
                    sub = scan_df.loc[scan_df["rank"] == r]
                    if sub.empty:
                        continue
                    ccv = float(sub["corcondia_pct"].iloc[0])
                    if np.isfinite(ccv) and ccv > corcondia_threshold_pct:
                        picked = r
                        break
                if picked is None:
                    valid = scan_df[np.isfinite(scan_df["corcondia_pct"])]
                    if not valid.empty:
                        idx = int(valid["corcondia_pct"].idxmax())
                        picked = int(scan_df.loc[idx, "rank"])
                    else:
                        picked = r_low
                chosen_rank = picked
                selection_note = (
                    f"Auto-selected rank {chosen_rank} in [{r_low}, {r_high}]: prefer the highest rank with "
                    f"CORCONDIA > {corcondia_threshold_pct:g}%; if none qualify, use the rank with maximum CORCONDIA."
                )

            update_progress(0.45, f"Fitting PARAFAC at rank {chosen_rank}")
            total_steps = max(n_starts + max(split_half_repeats, 0), 1)
            result = AdvancedAnalyzer.perform_parafac(
                datasets_snapshot,
                scope,
                rank=chosen_rank,
                n_starts=n_starts,
                random_state=random_state,
                split_half_repeats=split_half_repeats,
                progress_callback=lambda current, total, phase: update_progress(
                    0.45 + 0.5 * (current / max(total, 1)),
                    phase,
                ),
            )
            if auto_rank and scan_df is not None:
                result["auto_rank_mode"] = True
                result["auto_rank_scan"] = scan_df
                result["auto_rank_selection_note"] = selection_note
                result["auto_rank_corcondia_threshold_pct"] = float(corcondia_threshold_pct)
            update_progress(0.98, "Finalizing PARAFAC outputs.")
            with self.state_lock:
                self.state.parafac_results[scope_region] = result
                self.mark_dirty()
            return result
        return self.jobs.create_job("parafac", job, scope_region=scope_region)

    def _classify_sv_feature(self, feature: str) -> str:
        feature = str(feature or "").strip()
        if not feature:
            raise ValueError("Choose a fluorescence response feature before running the fit.")
        if feature.startswith("Peak_"):
            return "intensity_like"
        if feature == "Total_Volume" or (feature.startswith("Region_") and feature.endswith("_Vol")):
            return "integrated_intensity"
        if feature in {"FI", "BIX", "HIX_Zsolnay1999", "HIX_Ohno2002"} or feature.endswith("_Percent") or feature.startswith("HIX_"):
            return "index_like"
        return "custom"

    @staticmethod
    def _resolve_batch_feature_column(batch_df: pd.DataFrame, name: str) -> str:
        raw = str(name or "").strip()
        if not raw:
            raise ValueError("Feature name is empty.")
        cols = list(batch_df.columns)
        if raw in batch_df.columns:
            return raw
        stripped_map = {str(c).strip("\ufeff").strip(): c for c in cols}
        if raw in stripped_map:
            return stripped_map[raw]
        if raw.strip() in stripped_map:
            return stripped_map[raw.strip()]
        norm_key = raw.upper().replace(" ", "_").replace("-", "_")
        if norm_key == "HXI":
            norm_key = "HIX"
        if norm_key == "HIX":
            for prefer in ("HIX_Ohno2002", "HIX_Zsolnay1999"):
                if prefer in batch_df.columns:
                    return prefer
            for c in cols:
                sc = str(c).upper()
                if sc.startswith("HIX_"):
                    return c
        lower_exact = {str(c).lower(): c for c in cols}
        if raw.lower() in lower_exact:
            return lower_exact[raw.lower()]
        preview = ", ".join(str(c) for c in cols[:24])
        more = " …" if len(cols) > 24 else ""
        raise ValueError(
            f"Feature column not found in the batch table: {name!r}. "
            f"HIX is stored as HIX_Ohno2002 or HIX_Zsolnay1999 (you can type HIX). "
            f"Columns: {preview}{more}"
        )

    def create_stern_volmer_job(self, scope_region: str, feature: str, fit_mode: str = "stern_volmer", explicit_f0: Optional[float] = None, x_feature: Optional[str] = None) -> JobRecord:
        def job() -> Dict[str, Any]:
            scope = self.resolve_scope(scope_region)
            batch_df = self.state.batch_results.get(scope_region)
            if batch_df is None:
                batch_df = build_feature_table(self.state.datasets, scope)
                self.state.batch_results[scope_region] = batch_df
            resolved_y = self._resolve_batch_feature_column(batch_df, feature)
            feature_kind = self._classify_sv_feature(resolved_y)
            if fit_mode == "stern_volmer" and feature_kind not in {"intensity_like", "integrated_intensity"}:
                raise ValueError(
                    "Strict Stern-Volmer mode only supports intensity-like responses such as Peak_* or Region_*_Vol / Total_Volume. "
                    "Use generic_response for empirical concentration-response fitting of indices or custom features."
                )
            if fit_mode == "generic_response" and x_feature and str(x_feature).strip():
                resolved_x = self._resolve_batch_feature_column(batch_df, str(x_feature))
                merged = batch_df[[resolved_y, resolved_x]].dropna()
                if merged.empty:
                    raise ValueError(
                        f"No valid data points after removing NaN for features {resolved_y!r} and {resolved_x!r}. "
                        "Check for all-NaN columns in the batch table (re-run feature calculation after fixing data)."
                    )
                response_values = merged[resolved_y].tolist()
                concentration_values = merged[resolved_x].tolist()
            else:
                meta_df = None
                if self.state.sv_metadata_df is not None:
                    meta_df = self.state.sv_metadata_df.copy()
                elif self.state.labels_df is not None and "Concentration" in self.state.labels_df.columns:
                    meta_df = self.state.labels_df.copy()
                if meta_df is None:
                    if fit_mode == "generic_response":
                        raise ValueError(
                            "Generic mode: pick two different columns in the workbench — Response (Y) and Predictor (X) — "
                            "from the batch feature list, or upload concentration metadata / labels with a Concentration column. "
                            "A single index such as FI is the Y axis; you still need an X variable (another feature or [Q] from metadata)."
                        )
                    raise ValueError(
                        "No concentration data available. Upload a metadata file with a Concentration column, "
                        "or upload a labels file with Concentration via the workspace labels upload."
                    )
                if "Concentration" not in meta_df.columns:
                    raise ValueError("Metadata file must contain a Concentration column.")
                join_key = "SampleID" if "SampleID" in meta_df.columns else "SourceFile"
                merged = batch_df.merge(meta_df, on=join_key, how="inner")
                if merged.empty:
                    raise ValueError("No overlapping samples were found between the feature table and concentration metadata.")
                response_values = merged[resolved_y].tolist()
                concentration_values = merged["Concentration"].tolist()
            result = Analyzer.stern_volmer(
                response_values,
                concentration_values,
                explicit_f0=explicit_f0,
                fit_mode=fit_mode,
                response_label=resolved_y,
            )
            with self.state_lock:
                self.state.sv_results[scope_region] = result
                self.mark_dirty()
            return result
        return self.jobs.create_job("stern_volmer", job, scope_region=scope_region)

    @staticmethod
    def _script_safe_globals() -> Dict[str, Any]:
        """Restricted globals for user-submitted scripts.

        NOTE: numpy and pandas are exposed for analytical convenience; they
        still provide filesystem access (e.g. ``pd.read_csv``, ``np.load``).
        This sandbox prevents *accidental* misuse of Python builtins but is
        NOT a security boundary against malicious code.  Do not execute
        untrusted scripts from unknown sources.
        """
        import builtins
        allowed_builtins = {
            name: getattr(builtins, name)
            for name in (
                "abs", "all", "any", "bool", "dict", "enumerate", "filter",
                "float", "frozenset", "getattr", "hasattr", "int", "isinstance",
                "issubclass", "iter", "len", "list", "map", "max", "min",
                "next", "print", "range", "repr", "reversed", "round", "set",
                "slice", "sorted", "str", "sum", "tuple", "type", "zip",
                "True", "False", "None", "ValueError", "TypeError",
                "KeyError", "IndexError", "RuntimeError", "Exception",
                "StopIteration", "ZeroDivisionError",
            )
            if hasattr(builtins, name)
        }
        return {
            "__builtins__": allowed_builtins,
            "np": np,
            "pd": pd,
        }

    def create_script_job(self, scope_region: str, code: str, aux_file_ids: Optional[list[str]] = None) -> JobRecord:
        def job() -> Dict[str, Any]:
            scope = self.resolve_scope(scope_region)
            logger.info("Executing user script (scope=%s) in restricted sandbox.", scope_region)
            safe_globals = self._script_safe_globals()
            namespace: Dict[str, Any] = {}
            exec(code, safe_globals, namespace)
            if "run" not in namespace:
                raise ValueError("Script must define run(dataset, frame, scope, context=None).")
            context = self.make_script_context(scope_region, aux_file_ids=aux_file_ids)
            rows = []
            summaries = []
            with self.state_lock:
                datasets_snapshot = list(self.state.datasets)
            for dataset in datasets_snapshot:
                frame = dataset.get_scope_frame(scope)
                result = namespace["run"](dataset, frame, scope_region, context=context)
                if result is None:
                    continue
                values = result if isinstance(result, list) else [result]
                for value in values:
                    if isinstance(value, dict) and "summary" in value and len(value) == 1:
                        summaries.append(value["summary"])
                    elif isinstance(value, dict):
                        rows.append(value)
            table = pd.DataFrame(rows)
            with self.state_lock:
                self.mark_dirty()
            return {
                "table": table,
                "summaries": summaries,
                "scope_region": scope_region,
                "aux_file_ids": list(aux_file_ids or []),
                "column_schema": table.columns.tolist(),
                "sample_coverage": int(table["SampleID"].dropna().nunique()) if "SampleID" in table.columns else 0,
            }
        return self.jobs.create_job("script", job, scope_region=scope_region)

    def create_ml_export_job(self, scope_region: str, options: Optional[Dict[str, Any]] = None) -> JobRecord:
        def job() -> bytes:
            scope = self.resolve_scope(scope_region)
            with self.state_lock:
                if scope_region not in self.state.batch_results:
                    self.state.batch_results[scope_region] = build_feature_table(self.state.datasets, scope)
            return build_ml_export_archive(
                self.state.datasets,
                scope,
                self.state.export_config,
                self.state.batch_results.get(scope_region),
                self.state.labels_df,
                project_name=self.state.project_name or "SmartEEM",
                pca_result=self.state.pca_results.get(scope_region),
                parafac_result=self.state.parafac_results.get(scope_region),
                script_feature_sets=self.state.script_feature_sets,
                ml_options=options or {},
            )
        return self.jobs.create_job("ml_export", job, scope_region=scope_region)

    def create_report_job(self, scope_region: str, report_options: Optional[Dict[str, Any]] = None) -> JobRecord:
        def job() -> bytes:
            scope = self.resolve_scope(scope_region)
            html = ReportGenerator.generate_html_report(
                self.state.datasets,
                self.state.batch_results.get(scope_region),
                scope.label,
                processing_summary={
                    "input_data_contract": "Imported EEM matrices are assumed to be preprocessed upstream before SmartEEM analysis.",
                    "clip_enabled": self.state.processing.clip_enabled,
                    "clip_threshold": self.state.processing.clip_threshold,
                    "roi_enabled": self.state.processing.roi_enabled,
                    "roi_bounds": self.state.processing.roi_bounds,
                    "alignment_profile": self.state.alignment_profile,
                },
                pca_res=self.state.pca_results.get(scope_region),
                parafac_res=self.state.parafac_results.get(scope_region),
                stern_volmer_res=self.state.sv_results.get(scope_region),
                report_options=report_options,
            )
            self.state.report_options = report_options or {}
            self.state.last_report_html = html
            self.mark_dirty()
            return html
        return self.jobs.create_job("report", job, scope_region=scope_region)


class PathSafe:
    @staticmethod
    def make_id(name: str) -> str:
        return name.lower().replace(" ", "_").replace(".", "_")


workspace_service = WorkspaceService()
