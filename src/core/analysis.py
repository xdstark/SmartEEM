from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

import numpy as np
import pandas as pd
from scipy.optimize import curve_fit
from scipy.stats import t

logger = logging.getLogger(__name__)


def _linear_sv(q: np.ndarray, ksv: float, f0: float) -> np.ndarray:
    return f0 / (1.0 + ksv * q)


def _quadratic_sv(q: np.ndarray, k1: float, k2: float, f0: float) -> np.ndarray:
    return f0 / (1.0 + k1 * q + k2 * np.square(q))


def _combined_static_dynamic(q: np.ndarray, k_dynamic: float, k_static: float, f0: float) -> np.ndarray:
    return f0 / ((1.0 + k_dynamic * q) * (1.0 + k_static * q))


def _sphere_of_action(q: np.ndarray, ksv: float, v: float, f0: float) -> np.ndarray:
    return (f0 * np.exp(-v * q)) / (1.0 + ksv * q)


def _two_site_sv(q: np.ndarray, frac: float, k1: float, k2: float, f0: float) -> np.ndarray:
    frac = np.clip(frac, 0.0, 1.0)
    return f0 * (frac / (1.0 + k1 * q) + (1.0 - frac) / (1.0 + k2 * q))


@dataclass
class SVModel:
    name: str
    function: Callable[..., np.ndarray]
    initial: tuple
    bounds: tuple
    param_names: tuple

    def response_param_names(self, fit_mode: str) -> tuple[str, ...]:
        if fit_mode == "stern_volmer":
            return self.param_names
        generic_names = {
            "linear": ("Beta1", "Response0"),
            "quadratic": ("Beta1", "Beta2", "Response0"),
            "combined_static_dynamic": ("Beta_dynamic", "Beta_static", "Response0"),
            "sphere_of_action": ("Beta1", "Beta2", "Response0"),
            "two_site": ("Fraction", "Beta1", "Beta2", "Response0"),
        }
        return generic_names.get(self.name, self.param_names)


SV_MODELS = [
    SVModel("linear", _linear_sv, (0.1, 1.0), ([0.0, 0.0], [np.inf, np.inf]), ("Ksv", "F0")),
    SVModel(
        "quadratic",
        _quadratic_sv,
        (0.1, 0.01, 1.0),
        ([0.0, 0.0, 0.0], [np.inf, np.inf, np.inf]),
        ("K1", "K2", "F0"),
    ),
    SVModel(
        "combined_static_dynamic",
        _combined_static_dynamic,
        (0.1, 0.1, 1.0),
        ([0.0, 0.0, 0.0], [np.inf, np.inf, np.inf]),
        ("Kdynamic", "Kstatic", "F0"),
    ),
    SVModel(
        "sphere_of_action",
        _sphere_of_action,
        (0.1, 0.05, 1.0),
        ([0.0, 0.0, 0.0], [np.inf, np.inf, np.inf]),
        ("Ksv", "V", "F0"),
    ),
    SVModel(
        "two_site",
        _two_site_sv,
        (0.5, 0.1, 1.0, 1.0),
        ([0.0, 0.0, 0.0, 0.0], [1.0, np.inf, np.inf, np.inf]),
        ("Fraction", "K1", "K2", "F0"),
    ),
]


class Analyzer:
    @staticmethod
    def stern_volmer(
        intensities: List[float],
        concentrations: List[float],
        explicit_f0: Optional[float] = None,
        model_names: Optional[List[str]] = None,
        fit_mode: str = "stern_volmer",
        response_label: str = "Intensity",
    ) -> Dict:
        if fit_mode not in {"stern_volmer", "generic_response"}:
            raise ValueError("fit_mode must be 'stern_volmer' or 'generic_response'.")
        if len(intensities) != len(concentrations):
            raise ValueError("Intensities and concentrations must have the same length.")

        response_column = "Response"
        df = pd.DataFrame({"Concentration": concentrations, response_column: intensities}).sort_values("Concentration")
        df = df[np.isfinite(df["Concentration"]) & np.isfinite(df[response_column])]
        if len(df) < 3:
            raise ValueError("At least three valid Stern-Volmer points are required.")
        if (df[response_column] <= 0).any():
            raise ValueError("Fluorescence response values must be strictly positive for concentration-response fitting.")

        if explicit_f0 is None:
            zero_rows = df[df["Concentration"] == 0]
            if zero_rows.empty:
                if fit_mode == "stern_volmer":
                    raise ValueError("Stern-Volmer fitting requires [Q]=0 or an explicit F0.")
                raise ValueError("Generic concentration-response fitting requires a baseline response at [Q]=0 or an explicit F0.")
            explicit_f0 = float(zero_rows.iloc[0][response_column])
        if explicit_f0 <= 0:
            raise ValueError("F0 must be strictly positive.")

        x = df["Concentration"].to_numpy(dtype=float)
        y = df[response_column].to_numpy(dtype=float)
        selected_models = [model for model in SV_MODELS if model_names is None or model.name in model_names]
        model_results = []

        for model in selected_models:
            popt, pcov, fitted, residuals = Analyzer._fit_sv_model(model, x, y, explicit_f0)
            if popt is None:
                continue
            rss = float(np.sum(np.square(residuals)))
            tss = float(np.sum(np.square(y - np.mean(y))))
            r2 = np.nan if tss == 0 else 1.0 - (rss / tss)
            n = len(y)
            p = len(popt)
            k = p + 1  # +1 for error variance σ² (Burnham & Anderson, 2002)
            aicc = n * np.log(rss / n) + 2 * k if rss > 0 else -np.inf
            if n - k - 1 > 0:
                aicc += (2 * k * (k + 1)) / (n - k - 1)
            bic = n * np.log(rss / n) + k * np.log(n) if rss > 0 else -np.inf
            rmse = float(np.sqrt(rss / max(n - p, 1)))
            ci = Analyzer._confidence_intervals(model, fit_mode, x, popt, pcov)
            model_results.append(
                {
                    "Model": model.name,
                    "Parameters": {
                        name: float(value)
                        for name, value in zip(model.response_param_names(fit_mode), popt)
                    },
                    "R2": float(r2),
                    "AICc": float(aicc),
                    "BIC": float(bic),
                    "RMSE": rmse,
                    "Predicted": fitted.tolist(),
                    "Residuals": residuals.tolist(),
                    "ConfidenceIntervals": ci,
                    "ResponseMetric": response_label,
                    "FitMode": fit_mode,
                }
            )

        if not model_results:
            raise RuntimeError("No Stern-Volmer model converged.")

        comparison = pd.DataFrame(
            [
                {
                    "Model": item["Model"],
                    "R2": item["R2"],
                    "AICc": item["AICc"],
                    "BIC": item["BIC"],
                    "RMSE": item["RMSE"],
                }
                for item in model_results
            ]
        ).sort_values(["AICc", "BIC", "RMSE", "R2"], ascending=[True, True, True, False])
        best_model_name = str(comparison.iloc[0]["Model"])
        best_model = next(item for item in model_results if item["Model"] == best_model_name)

        ratio = explicit_f0 / y
        method_note = (
            "Physically interpretable Stern-Volmer mode for intensity-like fluorescence responses."
            if fit_mode == "stern_volmer"
            else "Generic concentration-response fitting mode. Parameter labels are empirical and should not be interpreted as Stern-Volmer constants without additional physical justification."
        )
        return {
            "F0": float(explicit_f0),
            "Concentration": x.tolist(),
            "Intensity": y.tolist(),
            "Ratio": ratio.tolist(),
            "FitMode": fit_mode,
            "ResponseMetric": response_label,
            "MethodNote": method_note,
            "ModelComparison": comparison,
            "BestModel": best_model,
            "AllModels": model_results,
        }

    @staticmethod
    def _fit_sv_model(model: SVModel, x: np.ndarray, y: np.ndarray, f0_guess: float):
        initial = list(model.initial)
        if model.param_names[-1] == "F0":
            initial[-1] = f0_guess
        try:
            popt, pcov = curve_fit(
                model.function,
                x,
                y,
                p0=initial,
                bounds=model.bounds,
                maxfev=50000,
            )
        except (RuntimeError, ValueError) as exc:
            logger.debug("Model '%s' did not converge: %s", model.name, exc)
            return None, None, None, None
        except Exception as exc:
            logger.warning("Unexpected error fitting model '%s': %s", model.name, exc)
            return None, None, None, None
        fitted = model.function(x, *popt)
        residuals = y - fitted
        return popt, pcov, fitted, residuals

    @staticmethod
    def _confidence_intervals(
        model: SVModel,
        fit_mode: str,
        x: np.ndarray,
        popt: np.ndarray,
        pcov: Optional[np.ndarray],
    ) -> Dict[str, List[float]]:
        n = len(x)
        p = len(popt)
        dof = n - p
        names = model.response_param_names(fit_mode)
        if pcov is None or dof <= 0:
            return {name: [np.nan, np.nan] for name in names}
        diagonal = np.diag(pcov)
        if np.any(~np.isfinite(diagonal)) or np.any(diagonal < 0):
            return {name: [np.nan, np.nan] for name in names}
        std_error = np.sqrt(diagonal)
        critical = float(t.ppf(0.975, dof))
        return {
            name: [float(value - critical * se), float(value + critical * se)]
            for name, value, se in zip(names, popt, std_error)
        }
