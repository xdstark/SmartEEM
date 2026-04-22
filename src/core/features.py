from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.integrate import trapezoid
from scipy.interpolate import RegularGridInterpolator


FEATURE_METADATA: Dict[str, Dict[str, str]] = {
    "FI": {
        "name": "Fluorescence Index",
        "formula": "FI = I(Ex370, Em470) / I(Ex370, Em520)",
        "citation": "McKnight et al. (2001) Limnol. Oceanogr. 46(1): 38–48; revised wavelengths per Cory & McKnight (2005) Limnol. Oceanogr. 50(5): 1537–1548",
        "interpretation": "FI ≈ 1.4: terrestrially-derived DOM; FI ≈ 1.9: microbially-derived DOM.",
    },
    "BIX": {
        "name": "Biological / Autochthonous Index",
        "formula": "BIX = I(Ex310, Em380) / I(Ex310, Em430)",
        "citation": "Huguet et al. (2009) Organic Geochemistry 40(6): 706–719",
        "interpretation": "BIX > 1.0: strong autochthonous; 0.8–1.0: moderate; < 0.8: low autochthonous.",
    },
    "HIX_Zsolnay1999": {
        "name": "Humification Index (Zsolnay 1999)",
        "formula": "HIX = H / L, where H = ∫Em(435–480) at Ex254, L = ∫Em(300–345) at Ex254",
        "citation": "Zsolnay et al. (1999) Chemosphere 38(1): 45–50",
        "interpretation": "Higher values indicate greater humification. Range typically 0–30+.",
    },
    "HIX_Ohno2002": {
        "name": "Humification Index (Ohno 2002)",
        "formula": "HIX = H / (H + L), where H = ∫Em(435–480) at Ex254, L = ∫Em(300–345) at Ex254",
        "citation": "Ohno (2002) Environmental Science & Technology 36(4): 742–746",
        "interpretation": "Bounded between 0 and 1. > 0.9: strongly humified; < 0.6: low humification.",
    },
    "Peak_B": {
        "name": "Peak B (Tyrosine-like)",
        "formula": "Local max near Ex275 / Em305–310",
        "citation": "Coble (1996) Marine Chemistry 51(4): 325–346",
        "interpretation": "Protein-like fluorescence (tyrosine).",
    },
    "Peak_T": {
        "name": "Peak T (Tryptophan-like)",
        "formula": "Local max near Ex275 / Em340",
        "citation": "Coble (1996) Marine Chemistry 51(4): 325–346",
        "interpretation": "Protein-like fluorescence (tryptophan).",
    },
    "Peak_A": {
        "name": "Peak A (UV Humic-like)",
        "formula": "Local max near Ex260 / Em420",
        "citation": "Coble (1996) Marine Chemistry 51(4): 325–346",
        "interpretation": "UV humic-like fluorescence.",
    },
    "Peak_M": {
        "name": "Peak M (Marine Humic-like)",
        "formula": "Local max near Ex312 / Em400",
        "citation": "Coble (1996) Marine Chemistry 51(4): 325–346; Parlanti et al. (2000) Organic Geochemistry 31(12): 1765–1781",
        "interpretation": "Marine humic-like or microbially-derived humic fluorescence.",
    },
    "Peak_C": {
        "name": "Peak C (Visible Humic-like)",
        "formula": "Local max near Ex350 / Em450",
        "citation": "Coble (1996) Marine Chemistry 51(4): 325–346",
        "interpretation": "Visible humic-like fluorescence.",
    },
    "Region_I_Vol": {
        "name": "FRI Region I Volume",
        "formula": "∫∫ I dEx dEm over Ex 200–250, Em 280–330 (Chen 2003: Ex 200–250)",
        "citation": "Chen et al. (2003) Environmental Science & Technology 37(24): 5701–5710",
        "interpretation": "Aromatic protein I (tyrosine-like).",
    },
    "Region_II_Vol": {
        "name": "FRI Region II Volume",
        "formula": "∫∫ I dEx dEm over Ex 200–250, Em 330–380 (Chen 2003: Ex 200–250)",
        "citation": "Chen et al. (2003) Environmental Science & Technology 37(24): 5701–5710",
        "interpretation": "Aromatic protein II (tryptophan-like).",
    },
    "Region_III_Vol": {
        "name": "FRI Region III Volume",
        "formula": "∫∫ I dEx dEm over Ex 200–250, Em 380–550 (Chen 2003: Ex 200–250)",
        "citation": "Chen et al. (2003) Environmental Science & Technology 37(24): 5701–5710",
        "interpretation": "Fulvic acid-like.",
    },
    "Region_IV_Vol": {
        "name": "FRI Region IV Volume",
        "formula": "∫∫ I dEx dEm over Ex 250–400, Em 280–380 (Chen 2003: Ex upper = 400)",
        "citation": "Chen et al. (2003) Environmental Science & Technology 37(24): 5701–5710",
        "interpretation": "Soluble microbial by-product-like.",
    },
    "Region_V_Vol": {
        "name": "FRI Region V Volume",
        "formula": "∫∫ I dEx dEm over Ex 250–400, Em 380–550 (Chen 2003: Ex upper = 400)",
        "citation": "Chen et al. (2003) Environmental Science & Technology 37(24): 5701–5710",
        "interpretation": "Humic acid-like.",
    },
    "Total_Volume": {
        "name": "FRI Total Fluorescence Volume",
        "formula": "Sum of Region I–V volumes",
        "citation": "Chen et al. (2003) Environmental Science & Technology 37(24): 5701–5710",
        "interpretation": "Overall fluorescence intensity across all five FRI regions.",
    },
}


class FeatureExtractor:
    DEFAULT_FRI_REGIONS = {
        "Region_I": (200.0, 250.0, 280.0, 330.0),
        "Region_II": (200.0, 250.0, 330.0, 380.0),
        "Region_III": (200.0, 250.0, 380.0, 550.0),
        "Region_IV": (250.0, 400.0, 280.0, 380.0),
        "Region_V": (250.0, 400.0, 380.0, 550.0),
    }

    @staticmethod
    def build_interpolator(df: pd.DataFrame) -> RegularGridInterpolator:
        return RegularGridInterpolator(
            (df.index.to_numpy(dtype=float), df.columns.to_numpy(dtype=float)),
            df.to_numpy(dtype=float),
            bounds_error=False,
            fill_value=np.nan,
        )

    @staticmethod
    def get_single_pair(df: pd.DataFrame, ex: float, em: float) -> float:
        interpolator = FeatureExtractor.build_interpolator(df)
        value = interpolator(np.array([[em, ex]], dtype=float))[0]
        return float(value)

    @staticmethod
    def get_sfs(df: pd.DataFrame, delta_lambda: float) -> pd.DataFrame:
        interpolator = FeatureExtractor.build_interpolator(df)
        intensities = []
        valid_ex = []
        for ex_val in df.columns.to_numpy(dtype=float):
            target_em = ex_val + delta_lambda
            if df.index.min() <= target_em <= df.index.max():
                value = interpolator(np.array([[target_em, ex_val]], dtype=float))[0]
                if np.isfinite(value):
                    intensities.append(float(value))
                    valid_ex.append(float(ex_val))
        return pd.DataFrame({"Intensity": intensities}, index=valid_ex)

    @staticmethod
    def calculate_indices(df: pd.DataFrame) -> dict:
        indices: dict = {}

        fi_470 = FeatureExtractor.get_single_pair(df, 370.0, 470.0)
        fi_520 = FeatureExtractor.get_single_pair(df, 370.0, 520.0)
        indices["FI"] = fi_470 / fi_520 if np.isfinite(fi_470) and np.isfinite(fi_520) and fi_520 != 0 else np.nan

        bix_380 = FeatureExtractor.get_single_pair(df, 310.0, 380.0)
        bix_430 = FeatureExtractor.get_single_pair(df, 310.0, 430.0)
        indices["BIX"] = bix_380 / bix_430 if np.isfinite(bix_380) and np.isfinite(bix_430) and bix_430 != 0 else np.nan

        ex_min = float(df.columns.min())
        ex_max = float(df.columns.max())
        hix_ex = 254.0
        if ex_min > hix_ex or ex_max < hix_ex:
            indices["HIX_Zsolnay1999"] = np.nan
            indices["HIX_Ohno2002"] = np.nan
            indices["HIX_Warning"] = f"Ex={hix_ex} nm outside data range (Ex {ex_min}–{ex_max} nm); HIX unreliable."
        else:
            ex_slice = FeatureExtractor.extract_emission_slice(df, hix_ex)
            low_band = ex_slice.loc[(ex_slice.index >= 300.0) & (ex_slice.index <= 345.0)]
            high_band = ex_slice.loc[(ex_slice.index >= 435.0) & (ex_slice.index <= 480.0)]
            l_area = trapezoid(low_band.to_numpy(dtype=float), low_band.index.to_numpy(dtype=float)) if len(low_band) > 1 else np.nan
            h_area = trapezoid(high_band.to_numpy(dtype=float), high_band.index.to_numpy(dtype=float)) if len(high_band) > 1 else np.nan

            if np.isfinite(h_area) and np.isfinite(l_area) and l_area != 0:
                indices["HIX_Zsolnay1999"] = h_area / l_area
            else:
                indices["HIX_Zsolnay1999"] = np.nan

            if np.isfinite(h_area) and np.isfinite(l_area) and (h_area + l_area) != 0:
                indices["HIX_Ohno2002"] = h_area / (h_area + l_area)
            else:
                indices["HIX_Ohno2002"] = np.nan

        return indices

    @staticmethod
    def extract_emission_slice(df: pd.DataFrame, ex: float) -> pd.Series:
        values = [FeatureExtractor.get_single_pair(df, ex, em) for em in df.index.to_numpy(dtype=float)]
        return pd.Series(values, index=df.index, name=f"Ex_{ex:g}")

    @staticmethod
    def calculate_peaks(df: pd.DataFrame, window: Tuple[float, float] = (15.0, 20.0)) -> dict:
        peak_defs = {
            "Peak_B": (275.0, 310.0),
            "Peak_T": (275.0, 340.0),
            "Peak_A": (260.0, 420.0),
            "Peak_M": (312.0, 400.0),
            "Peak_C": (350.0, 450.0),
        }
        peaks = {}
        for name, (ex_center, em_center) in peak_defs.items():
            peaks[name] = FeatureExtractor.local_peak_max(
                df,
                ex_center=ex_center,
                em_center=em_center,
                ex_half_window=window[0],
                em_half_window=window[1],
            )
        return peaks

    @staticmethod
    def local_peak_max(
        df: pd.DataFrame,
        ex_center: float,
        em_center: float,
        ex_half_window: float,
        em_half_window: float,
    ) -> float:
        subset = df.loc[
            (df.index >= em_center - em_half_window) & (df.index <= em_center + em_half_window),
            (df.columns >= ex_center - ex_half_window) & (df.columns <= ex_center + ex_half_window),
        ]
        if subset.empty:
            return np.nan
        return float(np.nanmax(subset.to_numpy(dtype=float)))

    @staticmethod
    def calculate_fri(df: pd.DataFrame, regions: Optional[Dict[str, Tuple[float, float, float, float]]] = None) -> dict:
        regions = regions or FeatureExtractor.DEFAULT_FRI_REGIONS
        results: Dict[str, float] = {}
        total_volume = 0.0
        valid_total = True

        for name, (ex_min, ex_max, em_min, em_max) in regions.items():
            subset = df.loc[
                (df.index >= em_min) & (df.index <= em_max),
                (df.columns >= ex_min) & (df.columns <= ex_max),
            ]
            if subset.empty:
                volume = 0.0
            else:
                volume = FeatureExtractor._integrate_region_excluding_missing(subset)
            results[f"{name}_Vol"] = volume
            if np.isfinite(volume):
                total_volume += float(volume)
            else:
                valid_total = False

        for name in regions:
            region_volume = results[f"{name}_Vol"]
            if not np.isfinite(region_volume) or not valid_total:
                results[f"{name}_Percent"] = np.nan
            else:
                results[f"{name}_Percent"] = 0.0 if total_volume == 0 else (float(region_volume) / total_volume) * 100.0
        results["Total_Volume"] = total_volume if valid_total else np.nan
        return results

    @staticmethod
    def _integrate_region_excluding_missing(subset: pd.DataFrame) -> float:
        """Integrate only across finite support and never coerce missing cells to zero."""
        values = subset.to_numpy(dtype=float)
        ex_axis = subset.columns.to_numpy(dtype=float)
        em_axis = subset.index.to_numpy(dtype=float)
        row_integrals: list[float] = []
        valid_em: list[float] = []

        for row_values, em in zip(values, em_axis):
            finite = np.isfinite(row_values)
            if np.count_nonzero(finite) < 2:
                continue
            row_integrals.append(float(trapezoid(row_values[finite], x=ex_axis[finite])))
            valid_em.append(float(em))

        if len(row_integrals) < 2:
            return 0.0
        return float(trapezoid(np.asarray(row_integrals, dtype=float), x=np.asarray(valid_em, dtype=float)))
