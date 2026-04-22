from __future__ import annotations

from copy import deepcopy
from typing import Iterable, Optional

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator

from core.models import AlignmentConfig, EEMDataset, GridAudit, ProcessingConfig, ROI_BOUNDS


class Preprocessor:
    @staticmethod
    def process_dataset(dataset: EEMDataset, config: ProcessingConfig) -> EEMDataset:
        processed = deepcopy(dataset)
        if config.clip_enabled:
            processed = Preprocessor.clip_values(processed, config.clip_threshold)
        if config.roi_enabled and config.roi_bounds:
            processed = Preprocessor.apply_roi(processed, config.roi_bounds)
        else:
            processed.roi_bounds = None
            processed.roi_data = None
            processed.roi_mask = None
        processed.grid_audit = Preprocessor.grid_audit(processed)
        return processed

    @staticmethod
    def clip_values(dataset: EEMDataset, min_val: float = 0.0) -> EEMDataset:
        data = dataset.full_data.copy()
        clipped = data < min_val
        data = data.mask(clipped, min_val)
        dataset.full_data = data
        return dataset

    @staticmethod
    def apply_roi(dataset: EEMDataset, roi_bounds: ROI_BOUNDS) -> EEMDataset:
        ex_min, ex_max, em_min, em_max = roi_bounds
        roi_data = dataset.full_data.loc[
            (dataset.full_data.index >= em_min) & (dataset.full_data.index <= em_max),
            (dataset.full_data.columns >= ex_min) & (dataset.full_data.columns <= ex_max),
        ]
        if roi_data.empty:
            raise ValueError("ROI selection produced an empty matrix.")
        dataset.roi_bounds = roi_bounds
        dataset.roi_data = roi_data
        dataset.roi_mask = dataset.full_mask.reindex(index=roi_data.index, columns=roi_data.columns, fill_value=False)
        if dataset.full_aligned is not None:
            dataset.roi_aligned = dataset.full_aligned.loc[roi_data.index, roi_data.columns]
            if dataset.full_aligned_mask is not None:
                dataset.roi_aligned_mask = dataset.full_aligned_mask.loc[roi_data.index, roi_data.columns]
        return dataset

    @staticmethod
    def align_datasets(
        datasets: Iterable[EEMDataset],
        config: AlignmentConfig,
        reference_sample_id: Optional[str] = None,
    ) -> list[EEMDataset]:
        datasets = [deepcopy(dataset) for dataset in datasets]
        if not datasets:
            return []
        if not config.enabled:
            for dataset in datasets:
                dataset.full_aligned = dataset.full_data.copy()
                dataset.full_aligned_mask = dataset.full_mask.copy()
                if dataset.roi_data is not None:
                    dataset.roi_aligned = dataset.roi_data.copy()
                    dataset.roi_aligned_mask = dataset.roi_mask.copy() if dataset.roi_mask is not None else None
            return datasets

        reference = next(
            (dataset for dataset in datasets if dataset.sample_id == reference_sample_id),
            datasets[0],
        )
        ref_em = reference.full_data.index.to_numpy(dtype=float)
        ref_ex = reference.full_data.columns.to_numpy(dtype=float)

        for dataset in datasets:
            aligned_df = Preprocessor.interpolate_to_grid(dataset.full_data, ref_em, ref_ex, config.interp_method)
            dataset.full_aligned = aligned_df
            if config.keep_mask:
                aligned_mask = Preprocessor.interpolate_mask(dataset.full_mask, ref_em, ref_ex)
                dataset.full_aligned_mask = aligned_mask
            else:
                dataset.full_aligned_mask = pd.DataFrame(False, index=ref_em, columns=ref_ex)
            if dataset.roi_bounds:
                dataset.roi_aligned = aligned_df.loc[
                    (aligned_df.index >= dataset.roi_bounds[2]) & (aligned_df.index <= dataset.roi_bounds[3]),
                    (aligned_df.columns >= dataset.roi_bounds[0]) & (aligned_df.columns <= dataset.roi_bounds[1]),
                ]
                dataset.roi_aligned_mask = dataset.full_aligned_mask.loc[
                    dataset.roi_aligned.index, dataset.roi_aligned.columns
                ]
            dataset.grid_audit = Preprocessor.grid_audit(
                dataset,
                reference_ex=ref_ex,
                reference_em=ref_em,
            )
        return datasets

    @staticmethod
    def interpolate_to_grid(df: pd.DataFrame, ref_em: np.ndarray, ref_ex: np.ndarray, method: str) -> pd.DataFrame:
        interpolator = RegularGridInterpolator(
            (df.index.to_numpy(dtype=float), df.columns.to_numpy(dtype=float)),
            df.to_numpy(dtype=float),
            method=method,
            bounds_error=False,
            fill_value=np.nan,
        )
        grid_em, grid_ex = np.meshgrid(ref_em, ref_ex, indexing="ij")
        coords = np.column_stack([grid_em.ravel(), grid_ex.ravel()])
        aligned = interpolator(coords).reshape(len(ref_em), len(ref_ex))
        return pd.DataFrame(aligned, index=ref_em, columns=ref_ex)

    @staticmethod
    def interpolate_mask(mask: pd.DataFrame, ref_em: np.ndarray, ref_ex: np.ndarray) -> pd.DataFrame:
        interpolator = RegularGridInterpolator(
            (mask.index.to_numpy(dtype=float), mask.columns.to_numpy(dtype=float)),
            mask.to_numpy(dtype=float),
            method="nearest",
            bounds_error=False,
            fill_value=1.0,
        )
        grid_em, grid_ex = np.meshgrid(ref_em, ref_ex, indexing="ij")
        coords = np.column_stack([grid_em.ravel(), grid_ex.ravel()])
        aligned = interpolator(coords).reshape(len(ref_em), len(ref_ex)) >= 0.5
        return pd.DataFrame(aligned, index=ref_em, columns=ref_ex)

    @staticmethod
    def grid_audit(
        dataset: EEMDataset,
        reference_ex: Optional[np.ndarray] = None,
        reference_em: Optional[np.ndarray] = None,
    ) -> GridAudit:
        df = dataset.full_aligned if dataset.full_aligned is not None else dataset.full_data
        mask_df = dataset.full_aligned_mask if dataset.full_aligned_mask is not None else dataset.full_mask
        ex = df.columns.to_numpy(dtype=float)
        em = df.index.to_numpy(dtype=float)
        return GridAudit(
            ex_min=float(ex.min()),
            ex_max=float(ex.max()),
            em_min=float(em.min()),
            em_max=float(em.max()),
            ex_step=float(np.mean(np.diff(ex))) if len(ex) > 1 else 0.0,
            em_step=float(np.mean(np.diff(em))) if len(em) > 1 else 0.0,
            ex_points=int(len(ex)),
            em_points=int(len(em)),
            ex_monotonic=bool(np.all(np.diff(ex) > 0)),
            em_monotonic=bool(np.all(np.diff(em) > 0)),
            nan_ratio=float(np.isnan(df.to_numpy(dtype=float)).mean()),
            mask_ratio=float(mask_df.to_numpy(dtype=bool).mean()),
            reference_match=bool(
                reference_ex is not None
                and reference_em is not None
                and np.array_equal(ex, reference_ex)
                and np.array_equal(em, reference_em)
            ),
        )

    @staticmethod
    def blank_subtraction(dataset: EEMDataset) -> EEMDataset:
        raise NotImplementedError(
            "Blank subtraction is not provided by SmartEEM. As a post-processing tool, "
            "SmartEEM assumes that blank subtraction, IFE correction, Raman normalization, "
            "and scatter removal have been applied upstream by the instrument software or "
            "dedicated preprocessing tools (e.g., drEEM, staRdom, eemR)."
        )

    @staticmethod
    def raman_normalization(dataset: EEMDataset) -> EEMDataset:
        raise NotImplementedError(
            "Raman normalization is not provided by SmartEEM. Input data should already "
            "be normalized to Raman units (R.U.) before import."
        )

    @staticmethod
    def ife_correction(dataset: EEMDataset) -> EEMDataset:
        raise NotImplementedError(
            "Inner filter effect (IFE) correction is not provided by SmartEEM. Input data "
            "should already be IFE-corrected before import."
        )

    @staticmethod
    def scatter_removal(dataset: EEMDataset) -> EEMDataset:
        raise NotImplementedError(
            "Scatter removal is not provided by SmartEEM. Rayleigh and Raman scatter lines "
            "should be removed or interpolated before import, especially for PARAFAC analysis."
        )
