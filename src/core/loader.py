from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, Iterable, List, Optional

import numpy as np
import pandas as pd

from core.models import EEMDataset

logger = logging.getLogger(__name__)


class ParserError(ValueError):
    """Raised when a file cannot be parsed into an EEM matrix."""


class UnknownFormatError(ParserError):
    """Raised when no parser can recognize the incoming file."""


class EEMParser(ABC):
    format_id: str
    instrument_type: str

    @abstractmethod
    def matches(self, filename: str, content: bytes) -> bool:
        raise NotImplementedError

    @abstractmethod
    def parse(self, filename: str, content: bytes, sample_id: str) -> EEMDataset:
        raise NotImplementedError


class AqualogParser(EEMParser):
    format_id = "horiba_aqualog_dat"
    instrument_type = "Horiba Aqualog"

    def matches(self, filename: str, content: bytes) -> bool:
        if not filename.lower().endswith(".dat"):
            return False
        header = content.decode("utf-8", errors="ignore").splitlines()
        if len(header) < 3:
            return False
        first = header[0].split("\t")
        second = header[1].strip().lower()
        return len(first) > 2 and ("nm" in second or second == "")

    def parse(self, filename: str, content: bytes, sample_id: str) -> EEMDataset:
        lines = content.decode("utf-8", errors="ignore").splitlines()
        if len(lines) < 3:
            raise ParserError(f"{filename}: file is too short for an Aqualog EEM.")

        header = [cell.strip() for cell in lines[0].split("\t")]
        ex_cells = header[1:] if header and not _is_number(header[0]) else header
        try:
            ex_axis = np.array([float(cell) for cell in ex_cells if cell], dtype=float)
        except ValueError as exc:
            raise ParserError(f"{filename}: excitation header is not numeric.") from exc

        if ex_axis.size < 2:
            raise ParserError(f"{filename}: expected at least two excitation wavelengths.")

        body = []
        for raw_line in lines[2:]:
            if not raw_line.strip():
                continue
            parts = [cell.strip() for cell in raw_line.split("\t")]
            if len(parts) < 2:
                continue
            body.append(parts)

        if len(body) < 2:
            raise ParserError(f"{filename}: expected a 2D EEM body after the header.")

        rows = []
        em_axis = []
        for parts in body:
            try:
                em_axis.append(float(parts[0]))
                rows.append([float(cell) for cell in parts[1:1 + len(ex_axis)]])
            except ValueError as exc:
                raise ParserError(f"{filename}: encountered a non-numeric body value.") from exc

        df = pd.DataFrame(rows, index=np.array(em_axis, dtype=float), columns=ex_axis)
        if df.shape[0] < 2 or df.shape[1] < 2:
            raise ParserError(f"{filename}: parsed matrix is too small for EEM analysis.")

        df = df.sort_index(axis=0).sort_index(axis=1)
        mask = pd.DataFrame(False, index=df.index, columns=df.columns)
        return EEMDataset(
            sample_id=sample_id,
            source_name=filename,
            instrument_type=self.instrument_type,
            format_id=self.format_id,
            full_data=df,
            full_mask=mask,
            meta={},
        )


class GenericCSVParser(EEMParser):
    """Parse EEM data from a standard CSV/TSV/TXT file.

    Expected layout (delimiter auto-detected from comma, tab, semicolon):

        Em\\Ex , 250 , 260 , 270 , ...     ← excitation wavelengths
        300   , 1.2 , 3.4 , 5.6 , ...     ← row per emission wavelength
        310   , 2.3 , 4.5 , 6.7 , ...
        ...

    The top-left cell (row 0, col 0) is treated as a label and ignored.
    This format is instrument-agnostic; users from any spectrometer can
    export or reorganize their data into this layout.
    """

    format_id = "generic_csv"
    instrument_type = "Generic CSV"

    _DELIMITERS = [",", "\t", ";"]

    def matches(self, filename: str, content: bytes) -> bool:
        return filename.lower().endswith((".csv", ".txt", ".tsv"))

    def _detect_delimiter(self, first_line: str) -> str:
        counts = {d: first_line.count(d) for d in self._DELIMITERS}
        best = max(counts, key=counts.get)  # type: ignore[arg-type]
        if counts[best] == 0:
            raise ParserError("Cannot detect delimiter in the header line.")
        return best

    def parse(self, filename: str, content: bytes, sample_id: str) -> EEMDataset:
        text = content.decode("utf-8", errors="ignore")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if len(lines) < 3:
            raise ParserError(f"{filename}: file needs at least a header + 2 data rows.")

        delim = self._detect_delimiter(lines[0])
        header_cells = [c.strip() for c in lines[0].split(delim)]

        ex_cells = header_cells[1:]
        try:
            ex_axis = np.array([float(c) for c in ex_cells if c], dtype=float)
        except ValueError as exc:
            raise ParserError(f"{filename}: excitation header is not numeric.") from exc
        if ex_axis.size < 2:
            raise ParserError(f"{filename}: expected at least 2 excitation wavelengths.")

        def _cell_float(cell: str) -> float:
            text = cell.strip()
            if text == "" or text.lower() in {"na", "nan", "n/a", "-", "--", "null"}:
                return float("nan")
            return float(text)

        em_axis: list[float] = []
        rows: list[list[float]] = []
        for raw_line in lines[1:]:
            parts = [c.strip() for c in raw_line.split(delim)]
            if len(parts) < 2:
                continue
            try:
                em_axis.append(float(parts[0]))
                rows.append([_cell_float(c) for c in parts[1:1 + len(ex_axis)]])
            except ValueError as exc:
                raise ParserError(f"{filename}: non-numeric value in data body.") from exc

        if len(rows) < 2:
            raise ParserError(f"{filename}: parsed matrix is too small for EEM analysis.")

        df = pd.DataFrame(rows, index=np.array(em_axis, dtype=float), columns=ex_axis)
        df = df.sort_index(axis=0).sort_index(axis=1)
        mask = pd.DataFrame(False, index=df.index, columns=df.columns)
        return EEMDataset(
            sample_id=sample_id,
            source_name=filename,
            instrument_type=self.instrument_type,
            format_id=self.format_id,
            full_data=df,
            full_mask=mask,
            meta={},
        )


class FormatDetector:
    def __init__(self, parsers: Optional[Iterable[EEMParser]] = None):
        self.parsers = list(parsers or [AqualogParser(), GenericCSVParser()])

    def detect(self, filename: str, content: bytes) -> EEMParser:
        for parser in self.parsers:
            if parser.matches(filename, content):
                return parser
        raise UnknownFormatError(f"{filename}: unsupported or unrecognized EEM format.")


class NormalizationAdapter:
    @staticmethod
    def adapt(dataset: EEMDataset) -> EEMDataset:
        dataset.full_data = dataset.full_data.sort_index(axis=0).sort_index(axis=1)
        dataset.full_mask = dataset.full_mask.reindex(index=dataset.full_data.index, columns=dataset.full_data.columns).fillna(False).astype(bool)
        NormalizationAdapter._check_scatter_artifacts(dataset)
        return dataset

    @staticmethod
    def _check_scatter_artifacts(dataset: EEMDataset) -> None:
        em = dataset.full_data.index.to_numpy(dtype=float)
        ex = dataset.full_data.columns.to_numpy(dtype=float)
        values = dataset.full_data.to_numpy(dtype=float)
        em_grid, ex_grid = np.meshgrid(em, ex, indexing="ij")
        scatter_zone = (np.abs(em_grid - ex_grid) < 15.0) | (np.abs(em_grid - 2 * ex_grid) < 15.0)
        rayleigh_count = int(np.sum(scatter_zone & np.isfinite(values) & (values > 0)))
        scatter_fraction = rayleigh_count / max(values.size, 1)
        if scatter_fraction > 0.01:
            logger.warning(
                "%s: potential Rayleigh/Raman scatter detected (%.1f%% of cells near scatter diagonals "
                "contain positive values). SmartEEM is a post-processing tool and assumes scatter removal, "
                "IFE correction, and Raman normalization were applied upstream. Unmasked scatter may "
                "compromise PARAFAC decomposition and fluorescence index calculations.",
                dataset.sample_id,
                scatter_fraction * 100,
            )


class EEMLoader:
    def __init__(self, detector: Optional[FormatDetector] = None):
        self.detector = detector or FormatDetector()

    def load_bytes(self, filename: str, content: bytes, sample_id: str) -> EEMDataset:
        parser = self.detector.detect(filename, content)
        dataset = parser.parse(filename=filename, content=content, sample_id=sample_id)
        return NormalizationAdapter.adapt(dataset)

    def load_file(self, file_path: Path, sample_id: str) -> EEMDataset:
        return self.load_bytes(file_path.name, file_path.read_bytes(), sample_id)


def _is_number(value: str) -> bool:
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True
