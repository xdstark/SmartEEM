from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd


ROI_BOUNDS = Tuple[float, float, float, float]


@dataclass
class ProcessingConfig:
    clip_enabled: bool = True
    clip_threshold: float = 0.0
    roi_enabled: bool = False
    roi_bounds: Optional[ROI_BOUNDS] = None


@dataclass
class AlignmentConfig:
    enabled: bool = True
    mode: str = "interpolate_to_reference"
    interp_method: str = "linear"
    keep_mask: bool = True


@dataclass
class ExportConfig:
    include_features: bool = True
    include_unfolded: bool = True
    include_tensor: bool = True
    include_labels: bool = True


@dataclass
class ChatMessage:
    role: str
    content: str
    created_at: str = ""
    evidence_cards: list[Dict[str, Any]] = field(default_factory=list)

    def to_payload(self) -> Dict[str, Any]:
        return {
            "role": self.role,
            "content": self.content,
            "created_at": self.created_at,
            "evidence_cards": self.evidence_cards,
        }


@dataclass
class ChatAttachment:
    attachment_id: str
    session_id: str
    name: str
    mime_type: str
    size: int
    storage_path: str = ""
    content_hash: str = ""
    parsed_summary: str = ""
    preview_rows: list[Dict[str, Any]] = field(default_factory=list)
    preview_columns: list[str] = field(default_factory=list)
    created_at: str = ""
    attachment_kind: str = "binary"

    def to_payload(self, include_storage_path: bool = False) -> Dict[str, Any]:
        payload = {
            "attachment_id": self.attachment_id,
            "session_id": self.session_id,
            "name": self.name,
            "mime_type": self.mime_type,
            "size": self.size,
            "content_hash": self.content_hash,
            "parsed_summary": self.parsed_summary,
            "preview_rows": self.preview_rows,
            "preview_columns": self.preview_columns,
            "created_at": self.created_at,
            "attachment_kind": self.attachment_kind,
        }
        if include_storage_path:
            payload["storage_path"] = self.storage_path
        return payload


@dataclass
class AIContextBlock:
    block_id: str
    block_type: str
    source_module: str
    title: str
    scope_region: str
    summary_text: str
    table_excerpt: list[Dict[str, Any]] = field(default_factory=list)
    table_columns: list[str] = field(default_factory=list)
    figure_refs: list[Dict[str, Any]] = field(default_factory=list)
    sample_ids: list[str] = field(default_factory=list)
    created_at: str = ""

    def to_payload(self) -> Dict[str, Any]:
        return {
            "block_id": self.block_id,
            "block_type": self.block_type,
            "source_module": self.source_module,
            "title": self.title,
            "scope_region": self.scope_region,
            "summary_text": self.summary_text,
            "table_excerpt": self.table_excerpt,
            "table_columns": self.table_columns,
            "figure_refs": self.figure_refs,
            "sample_ids": self.sample_ids,
            "created_at": self.created_at,
        }


@dataclass
class ChatSession:
    session_id: str
    title: str
    title_mode: str = "auto_summary"
    messages: list[ChatMessage] = field(default_factory=list)
    selected_block_ids: list[str] = field(default_factory=list)
    attachment_ids: list[str] = field(default_factory=list)
    web_enabled: bool = False
    created_at: str = ""
    updated_at: str = ""
    last_active_at: str = ""

    def to_payload(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "title": self.title,
            "title_mode": self.title_mode,
            "messages": [message.to_payload() for message in self.messages],
            "selected_block_ids": self.selected_block_ids,
            "attachment_ids": self.attachment_ids,
            "web_enabled": self.web_enabled,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_active_at": self.last_active_at,
        }


@dataclass
class ScriptFeatureSet:
    feature_set_id: str
    name: str
    description: str
    scope_region: str
    code: str
    table: pd.DataFrame
    summaries: list[str] = field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""
    aux_dependencies: list[Dict[str, Any]] = field(default_factory=list)
    dependency_status: str = "valid"

    @property
    def column_schema(self) -> list[str]:
        return self.table.columns.tolist()

    @property
    def sample_coverage(self) -> int:
        if "SampleID" not in self.table.columns:
            return 0
        return int(self.table["SampleID"].dropna().nunique())

    @property
    def row_count(self) -> int:
        return int(len(self.table))

    def to_manifest(self) -> Dict[str, Any]:
        return {
            "feature_set_id": self.feature_set_id,
            "name": self.name,
            "description": self.description,
            "scope_region": self.scope_region,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "aux_dependencies": self.aux_dependencies,
            "dependency_status": self.dependency_status,
            "column_schema": self.column_schema,
            "sample_coverage": self.sample_coverage,
            "row_count": self.row_count,
        }


@dataclass(frozen=True)
class AnalysisScope:
    region: str
    space: str

    @property
    def value(self) -> str:
        return f"{self.region}_{self.space}"

    @property
    def label(self) -> str:
        mapping = {
            "full_raw": "Full Raw",
            "full_aligned": "Full Aligned",
            "roi_raw": "ROI Raw",
            "roi_aligned": "ROI Aligned",
        }
        return mapping[self.value]

    @classmethod
    def from_value(cls, value: str) -> "AnalysisScope":
        region, space = value.split("_", maxsplit=1)
        return cls(region=region, space=space)


AVAILABLE_SCOPES = [
    AnalysisScope("full", "raw"),
    AnalysisScope("full", "aligned"),
    AnalysisScope("roi", "raw"),
    AnalysisScope("roi", "aligned"),
]


@dataclass
class GridAudit:
    ex_min: float
    ex_max: float
    em_min: float
    em_max: float
    ex_step: float
    em_step: float
    ex_points: int
    em_points: int
    ex_monotonic: bool
    em_monotonic: bool
    nan_ratio: float
    mask_ratio: float
    reference_match: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ex_min": self.ex_min,
            "ex_max": self.ex_max,
            "em_min": self.em_min,
            "em_max": self.em_max,
            "ex_step": self.ex_step,
            "em_step": self.em_step,
            "ex_points": self.ex_points,
            "em_points": self.em_points,
            "ex_monotonic": self.ex_monotonic,
            "em_monotonic": self.em_monotonic,
            "nan_ratio": self.nan_ratio,
            "mask_ratio": self.mask_ratio,
            "reference_match": self.reference_match,
        }


@dataclass
class EEMDataset:
    sample_id: str
    source_name: str
    instrument_type: str
    format_id: str
    full_data: pd.DataFrame
    full_mask: pd.DataFrame
    source_path: Optional[Path] = None
    meta: Dict[str, Any] = field(default_factory=dict)
    roi_bounds: Optional[ROI_BOUNDS] = None
    roi_data: Optional[pd.DataFrame] = None
    roi_mask: Optional[pd.DataFrame] = None
    full_aligned: Optional[pd.DataFrame] = None
    full_aligned_mask: Optional[pd.DataFrame] = None
    roi_aligned: Optional[pd.DataFrame] = None
    roi_aligned_mask: Optional[pd.DataFrame] = None
    grid_audit: Optional[GridAudit] = None

    @property
    def ex_axis_full(self) -> np.ndarray:
        return self.full_data.columns.to_numpy(dtype=float)

    @property
    def em_axis_full(self) -> np.ndarray:
        return self.full_data.index.to_numpy(dtype=float)

    def get_scope_frame(self, scope: AnalysisScope) -> pd.DataFrame:
        if scope.region == "full" and scope.space == "raw":
            return self.full_data
        if scope.region == "full" and scope.space == "aligned":
            if self.full_aligned is None:
                raise ValueError(f"{self.sample_id} has no aligned full matrix.")
            return self.full_aligned
        if scope.region == "roi" and scope.space == "raw":
            if self.roi_data is None:
                raise ValueError(f"{self.sample_id} has no ROI matrix.")
            return self.roi_data
        if scope.region == "roi" and scope.space == "aligned":
            if self.roi_aligned is None:
                raise ValueError(f"{self.sample_id} has no aligned ROI matrix.")
            return self.roi_aligned
        raise ValueError(f"Unsupported scope: {scope.value}")

    def get_scope_mask(self, scope: AnalysisScope) -> pd.DataFrame:
        if scope.region == "full" and scope.space == "raw":
            return self.full_mask
        if scope.region == "full" and scope.space == "aligned":
            return self.full_aligned_mask if self.full_aligned_mask is not None else self.full_mask
        if scope.region == "roi" and scope.space == "raw":
            if self.roi_mask is None:
                raise ValueError(f"{self.sample_id} has no ROI mask.")
            return self.roi_mask
        if scope.region == "roi" and scope.space == "aligned":
            if self.roi_aligned_mask is None:
                raise ValueError(f"{self.sample_id} has no aligned ROI mask.")
            return self.roi_aligned_mask
        raise ValueError(f"Unsupported scope: {scope.value}")

    def to_manifest(self) -> Dict[str, Any]:
        return {
            "sample_id": self.sample_id,
            "source_name": self.source_name,
            "instrument_type": self.instrument_type,
            "format_id": self.format_id,
            "source_path": str(self.source_path) if self.source_path else None,
            "meta": self.meta,
            "roi_bounds": self.roi_bounds,
            "grid_audit": self.grid_audit.to_dict() if self.grid_audit else None,
        }
