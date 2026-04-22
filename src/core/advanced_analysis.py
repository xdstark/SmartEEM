from __future__ import annotations

import base64
import logging
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import tensorly as tl
from openai import OpenAI
from scipy.cluster.hierarchy import dendrogram, linkage
from scipy.optimize import linear_sum_assignment
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler
from tensorly.decomposition import non_negative_parafac

from core.models import AnalysisScope, EEMDataset

logger = logging.getLogger(__name__)


class AdvancedAnalyzer:
    @staticmethod
    def _chat_completion_reply(client: OpenAI, model_id: str, messages: List[Dict], image_bytes: bytes = None) -> Dict[str, object]:
        final_messages = list(messages)
        if image_bytes and final_messages and final_messages[-1]["role"] == "user":
            b64_image = base64.b64encode(image_bytes).decode("utf-8")
            original_text = final_messages[-1]["content"]
            final_messages[-1]["content"] = [
                {"type": "text", "text": original_text},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_image}"}},
            ]
        response = client.chat.completions.create(model=model_id, messages=final_messages, stream=False)
        return {"text": response.choices[0].message.content or "", "web_used": False}

    @staticmethod
    def _extract_response_text(response: object) -> str:
        output_text = getattr(response, "output_text", None)
        if output_text:
            return output_text
        output = getattr(response, "output", None) or []
        fragments: list[str] = []
        for item in output:
            content = getattr(item, "content", None) or []
            for chunk in content:
                if getattr(chunk, "type", "") in {"output_text", "text"}:
                    text = getattr(chunk, "text", "")
                    if text:
                        fragments.append(text)
        return "\n".join(fragment for fragment in fragments if fragment)

    @staticmethod
    def _response_used_web(response: object) -> bool:
        output = getattr(response, "output", None) or []
        for item in output:
            item_type = getattr(item, "type", "")
            if item_type == "web_search_call":
                return True
            content = getattr(item, "content", None) or []
            for chunk in content:
                if getattr(chunk, "type", "") == "web_search_call":
                    return True
        return False

    @staticmethod
    def _responses_input(messages: List[Dict], image_bytes: bytes = None) -> List[Dict]:
        payload = []
        for index, message in enumerate(messages):
            content = [{"type": "input_text", "text": str(message.get("content", ""))}]
            if image_bytes and index == len(messages) - 1 and message.get("role") == "user":
                content.append(
                    {
                        "type": "input_image",
                        "image_url": f"data:image/jpeg;base64,{base64.b64encode(image_bytes).decode('utf-8')}",
                    }
                )
            payload.append({"role": message.get("role", "user"), "content": content})
        return payload

    @staticmethod
    def chat_with_doubao(api_key: str, model_id: str, messages: List[Dict], image_bytes: bytes = None, web_enabled: bool = False) -> Dict[str, object]:
        if not api_key or not model_id:
            return {"text": "Please provide valid API Key and Endpoint ID (Model).", "web_used": False}
        client = OpenAI(api_key=api_key, base_url="https://ark.cn-beijing.volces.com/api/v3")
        try:
            if web_enabled:
                try:
                    response = client.responses.create(
                        model=model_id,
                        tools=[{"type": "web_search"}],
                        input=AdvancedAnalyzer._responses_input(messages, image_bytes=image_bytes),
                    )
                    return {
                        "text": AdvancedAnalyzer._extract_response_text(response) or "",
                        "web_used": AdvancedAnalyzer._response_used_web(response),
                    }
                except Exception as exc:
                    error_text = str(exc)
                    if "ToolNotOpen" in error_text or "has not activated web search" in error_text:
                        fallback = AdvancedAnalyzer._chat_completion_reply(client, model_id, messages, image_bytes=image_bytes)
                        fallback["text"] = (
                            "Web search is not activated for this Doubao account, so SmartEEM fell back to project-only mode. "
                            "Enable the Volcengine content plugin or turn off Web Search in the current session.\n\n"
                            f"{fallback['text']}"
                        ).strip()
                        return fallback
                    raise

            return AdvancedAnalyzer._chat_completion_reply(client, model_id, messages, image_bytes=image_bytes)
        except Exception as exc:
            return {"text": f"Doubao API Error: {exc}", "web_used": False}

    @staticmethod
    def build_copilot_messages(
        *,
        user_message: str,
        context_blocks: Optional[List[Dict]] = None,
        attachments: Optional[List[Dict]] = None,
        web_enabled: bool = False,
        message_history: Optional[List[Dict]] = None,
    ) -> List[Dict]:
        system_sections = [
            "You are SmartEEM AI Copilot, an expert in fluorescence EEM analysis, DOM interpretation, chemometrics, and environmental data reasoning.",
            "Use selected analysis result blocks and session attachments as primary evidence.",
            "If evidence is insufficient, say so explicitly and separate model inference from evidence-backed statements.",
            f"Web search enabled: {'yes' if web_enabled else 'no'}. If disabled, do not claim web-derived knowledge.",
        ]
        if context_blocks:
            rendered_blocks = []
            for block in context_blocks:
                rendered = [
                    f"[{block.get('source_module', 'Context')}] {block.get('title', 'Untitled')}",
                    f"Scope: {block.get('scope_region', 'full')}",
                    f"Summary: {block.get('summary_text', '')}",
                ]
                excerpt = block.get("table_excerpt") or []
                if excerpt:
                    rendered.append(f"Table excerpt: {excerpt}")
                figure_refs = block.get("figure_refs") or []
                if figure_refs:
                    rendered.append(f"Figure refs: {figure_refs}")
                rendered_blocks.append("\n".join(rendered))
            system_sections.append("Selected analysis context blocks:\n" + "\n\n".join(rendered_blocks))
        if attachments:
            rendered_attachments = []
            for attachment in attachments:
                rendered = [
                    f"Attachment: {attachment.get('name', 'unknown')}",
                    f"Type: {attachment.get('attachment_kind', attachment.get('mime_type', 'unknown'))}",
                    f"Summary: {attachment.get('parsed_summary', '')}",
                ]
                preview_rows = attachment.get("preview_rows") or []
                if preview_rows:
                    rendered.append(f"Preview rows: {preview_rows}")
                rendered_attachments.append("\n".join(rendered))
            system_sections.append("Session attachments:\n" + "\n\n".join(rendered_attachments))

        messages = [{"role": "system", "content": "\n\n".join(system_sections)}]
        for item in message_history or []:
            if item.get("role") in {"user", "assistant"}:
                messages.append({"role": item["role"], "content": item.get("content", "")})
        messages.append({"role": "user", "content": user_message})
        return messages

    @staticmethod
    def generate_context_from_data(
        batch_results: Optional[pd.DataFrame],
        pca_res: Optional[Dict] = None,
        parafac_res: Optional[Dict] = None,
        scope_label: str = "",
        instrument_type: str = "",
    ) -> str:
        sections = [
            "You are an expert in dissolved organic matter (DOM), EEM fluorescence spectroscopy, and chemometrics.",
            f"Current scope: {scope_label or 'N/A'}",
            f"Instrument type: {instrument_type or 'N/A'}",
        ]
        if batch_results is not None and not batch_results.empty:
            numeric = batch_results.select_dtypes(include=[np.number])
            if not numeric.empty:
                sections.append("Fluorescence feature summary:\n" + numeric.describe().round(4).to_string())
        if pca_res:
            evr = pca_res.get("explained_variance_ratio", pca_res.get("explained_variance", []))
            sections.append(
                "PCA summary:\n"
                f"Explained variance ratio={np.round(evr, 4).tolist()}\n"
                f"Top outliers={pca_res['outliers'].head(5).to_dict(orient='records') if 'outliers' in pca_res else []}"
            )
        if parafac_res:
            sections.append(
                "PARAFAC summary:\n"
                f"Best rank={parafac_res.get('rank')}, R2={parafac_res.get('r2'):.4f}, "
                f"Split-half={parafac_res.get('split_half_consistency', np.nan):.4f}"
            )
        return "\n\n".join(sections)

    @staticmethod
    def _scope_frames_and_masks(
        datasets: List[EEMDataset],
        scope: AnalysisScope,
    ) -> tuple[list[pd.DataFrame], list[pd.DataFrame], np.ndarray, np.ndarray, List[str]]:
        if not datasets:
            raise ValueError("No datasets available.")
        frames = [dataset.get_scope_frame(scope) for dataset in datasets]
        masks = [dataset.get_scope_mask(scope) for dataset in datasets]
        ref_em = frames[0].index.to_numpy(dtype=float)
        ref_ex = frames[0].columns.to_numpy(dtype=float)
        for frame in frames[1:]:
            if not (
                np.array_equal(frame.index.to_numpy(dtype=float), ref_em)
                and np.array_equal(frame.columns.to_numpy(dtype=float), ref_ex)
            ):
                raise ValueError("All datasets must share the same wavelength grid under the selected scope.")
        for frame, mask in zip(frames, masks):
            if frame.shape != mask.shape:
                raise ValueError("Mask dimensions must match the associated EEM frame.")
        sample_ids = [dataset.sample_id for dataset in datasets]
        return frames, masks, ref_em, ref_ex, sample_ids

    @staticmethod
    def prepare_scope_tensor(
        datasets: List[EEMDataset],
        scope: AnalysisScope,
    ) -> Dict[str, object]:
        frames, masks, em_axis, ex_axis, sample_ids = AdvancedAnalyzer._scope_frames_and_masks(datasets, scope)
        observed = []
        filled = []
        for frame, mask in zip(frames, masks):
            values = frame.to_numpy(dtype=float)
            current_observed = np.isfinite(values) & ~mask.to_numpy(dtype=bool)
            observed.append(current_observed)
            filled.append(np.where(current_observed, values, 0.0))
        observed_mask = np.stack(observed, axis=0)
        tensor = np.stack(filled, axis=0)
        common_support = np.all(observed_mask, axis=0)
        return {
            "tensor": tensor,
            "observed_mask": observed_mask,
            "common_support": common_support,
            "support_fraction": float(common_support.mean()),
            "observed_fraction_by_sample": [float(mask.mean()) for mask in observed_mask],
            "em_axis": em_axis,
            "ex_axis": ex_axis,
            "sample_ids": sample_ids,
        }

    @staticmethod
    def stack_scope(datasets: List[EEMDataset], scope: AnalysisScope) -> tuple[np.ndarray, np.ndarray, np.ndarray, List[str]]:
        prepared = AdvancedAnalyzer.prepare_scope_tensor(datasets, scope)
        return (
            prepared["tensor"],
            prepared["em_axis"],
            prepared["ex_axis"],
            prepared["sample_ids"],
        )

    @staticmethod
    def _flatten_common_support(prepared: Dict[str, object]) -> tuple[np.ndarray, np.ndarray]:
        tensor = prepared["tensor"]
        flat_support = prepared["common_support"].reshape(-1)
        if not np.any(flat_support):
            raise ValueError("No common valid wavelength pairs remain after mask-aware screening.")
        return tensor.reshape(tensor.shape[0], -1)[:, flat_support], flat_support

    @staticmethod
    def _support_labels(ex_axis: np.ndarray, em_axis: np.ndarray, flat_support: np.ndarray) -> list[str]:
        labels: list[str] = []
        for em, ex, keep in zip(np.repeat(em_axis, len(ex_axis)), np.tile(ex_axis, len(em_axis)), flat_support):
            if keep:
                labels.append(f"Ex{float(ex):g}_Em{float(em):g}")
        return labels

    @staticmethod
    def _support_frame(common_support: np.ndarray, em_axis: np.ndarray, ex_axis: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(common_support, index=em_axis, columns=ex_axis)

    @staticmethod
    def _rehydrate_loadings(
        components: np.ndarray,
        em_axis: np.ndarray,
        ex_axis: np.ndarray,
        flat_support: np.ndarray,
    ) -> list[pd.DataFrame]:
        matrices = []
        for component in components:
            values = np.full(len(flat_support), np.nan, dtype=float)
            values[flat_support] = component
            matrices.append(pd.DataFrame(values.reshape(len(em_axis), len(ex_axis)), index=em_axis, columns=ex_axis))
        return matrices

    @staticmethod
    def _support_qc(prepared: Dict[str, object]) -> Dict[str, object]:
        common_support = prepared["common_support"]
        return {
            "common_support_fraction": float(prepared["support_fraction"]),
            "common_support_pairs": int(np.sum(common_support)),
            "observed_fraction_by_sample": [float(value) for value in prepared["observed_fraction_by_sample"]],
        }

    @staticmethod
    def _masked_rss(tensor: np.ndarray, reconstruction: np.ndarray, observed_mask: np.ndarray) -> float:
        residual = (tensor - reconstruction)[observed_mask]
        return float(np.sum(np.square(residual)))

    @staticmethod
    def _masked_tss(tensor: np.ndarray, observed_mask: np.ndarray) -> float:
        observed_values = tensor[observed_mask]
        return float(np.sum(np.square(observed_values)))

    @staticmethod
    def _masked_tss_centered(tensor: np.ndarray, observed_mask: np.ndarray) -> float:
        observed_values = tensor[observed_mask]
        return float(np.sum(np.square(observed_values - np.mean(observed_values))))

    @staticmethod
    def _tucker_congruence_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        """Pairwise Tucker Congruence Coefficients between columns of *a* and *b*.

        TCC is cosine similarity without mean-centering, the standard metric
        for comparing PARAFAC loadings (Murphy et al. 2013, Anal. Methods).
        """
        norm_a = np.linalg.norm(a, axis=0, keepdims=True)
        norm_b = np.linalg.norm(b, axis=0, keepdims=True)
        norm_a = np.where(norm_a == 0, 1.0, norm_a)
        norm_b = np.where(norm_b == 0, 1.0, norm_b)
        return (a / norm_a).T @ (b / norm_b)

    @staticmethod
    def _component_alignment(
        em_a: np.ndarray,
        ex_a: np.ndarray,
        em_b: np.ndarray,
        ex_b: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Align components between two PARAFAC solutions.

        Emission and excitation modes are compared **separately** via Tucker
        Congruence Coefficients (Murphy et al. 2013).  The Hungarian algorithm
        minimises 1 − mean(TCC_em, TCC_ex) to find the best one-to-one
        component mapping.

        Returns ``(row_ind, col_ind, mean_tcc, tcc_em, tcc_ex)`` where the
        last three arrays have length ``min(rank_a, rank_b)``.
        """
        tcc_em = AdvancedAnalyzer._tucker_congruence_matrix(em_a, em_b)
        tcc_ex = AdvancedAnalyzer._tucker_congruence_matrix(ex_a, ex_b)
        mean_tcc = (tcc_em + tcc_ex) / 2.0
        cost = 1.0 - mean_tcc
        cost = np.nan_to_num(cost, nan=1.0, posinf=1.0, neginf=1.0)
        row_ind, col_ind = linear_sum_assignment(cost)
        return (
            row_ind,
            col_ind,
            mean_tcc[row_ind, col_ind],
            tcc_em[row_ind, col_ind],
            tcc_ex[row_ind, col_ind],
        )

    @staticmethod
    def _corcondia(
        tensor: np.ndarray,
        factors: list[np.ndarray],
        observed_mask: Optional[np.ndarray] = None,
    ) -> float:
        rank = factors[0].shape[1]
        reconstruction = tl.cp_to_tensor((None, factors))
        tensor_for_core = np.where(observed_mask, tensor, reconstruction) if observed_mask is not None else tensor
        pinv_factors = [np.linalg.pinv(factor) for factor in factors]
        core = tl.tenalg.multi_mode_dot(tensor_for_core, pinv_factors, modes=[0, 1, 2])
        ideal = np.zeros((rank, rank, rank), dtype=float)
        ideal[np.arange(rank), np.arange(rank), np.arange(rank)] = 1.0
        denom = float(np.sum(np.square(ideal)))
        if denom == 0:
            return np.nan
        return float(100.0 * (1.0 - float(np.sum(np.square(core - ideal))) / denom))

    @staticmethod
    def _parafac_fit(
        tensor: np.ndarray,
        observed_mask: np.ndarray,
        rank: int,
        random_state: int,
        n_iter_max: int,
    ) -> tuple[list[np.ndarray], np.ndarray, float]:
        weights, factors = non_negative_parafac(
            tensor,
            rank=rank,
            init="random",
            tol=1e-6,
            n_iter_max=n_iter_max,
            random_state=random_state,
            mask=observed_mask,
        )
        if weights is None:
            adjusted_factors = [factor.copy() for factor in factors]
        else:
            adjusted_factors = [factors[0] * np.asarray(weights, dtype=float)[np.newaxis, :], factors[1], factors[2]]
        reconstruction = tl.cp_to_tensor((None, adjusted_factors))
        rss = AdvancedAnalyzer._masked_rss(tensor, reconstruction, observed_mask)
        return adjusted_factors, reconstruction, rss

    @staticmethod
    def _random_start_summary(
        starts: list[Dict[str, object]],
        best_factors: list[np.ndarray],
    ) -> pd.DataFrame:
        rows = []
        for item in starts:
            _, _, similarity, _, _ = AdvancedAnalyzer._component_alignment(
                best_factors[1],
                best_factors[2],
                item["factors"][1],
                item["factors"][2],
            )
            rows.append(
                {
                    "Start": int(item["start"]),
                    "RSS": float(item["rss"]),
                    "MeanComponentSimilarity": float(np.nanmean(similarity)),
                }
            )
        return pd.DataFrame(rows).sort_values(["RSS", "Start"], ascending=[True, True]).reset_index(drop=True)

    @staticmethod
    def _validation_summary(
        rank: int,
        r2: float,
        r2_centered: float,
        corcondia: float,
        corcondia_note: str,
        split_half: float,
        split_half_tcc_em: float,
        split_half_tcc_ex: float,
        support_fraction: float,
        observed_fraction_by_sample: list[float],
    ) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "Rank": int(rank),
                    "R2_Observed": float(r2),
                    "R2_Centered": float(r2_centered),
                    "CoreConsistency": float(corcondia) if np.isfinite(corcondia) else np.nan,
                    "CoreConsistencyNote": corcondia_note,
                    "SplitHalfTCC": float(split_half) if np.isfinite(split_half) else np.nan,
                    "SplitHalfTCC_Em": float(split_half_tcc_em) if np.isfinite(split_half_tcc_em) else np.nan,
                    "SplitHalfTCC_Ex": float(split_half_tcc_ex) if np.isfinite(split_half_tcc_ex) else np.nan,
                    "CommonSupportFraction": float(support_fraction),
                    "MeanObservedFraction": float(np.mean(observed_fraction_by_sample)) if observed_fraction_by_sample else np.nan,
                }
            ]
        )

    @staticmethod
    def _sample_diagnostics(
        tensor: np.ndarray,
        reconstruction: np.ndarray,
        observed_mask: np.ndarray,
        a_scores: pd.DataFrame,
        sample_ids: list[str],
    ) -> pd.DataFrame:
        """Per-sample leverage and residual analysis (Murphy et al. 2013).

        Leverage measures how influential a sample's score vector is relative
        to the full score matrix.  High-leverage samples with large residuals
        are candidate outliers that should be inspected before accepting the
        PARAFAC model.
        """
        A = a_scores.to_numpy(dtype=float)
        AtA = A.T @ A
        try:
            AtA_inv = np.linalg.inv(AtA)
        except np.linalg.LinAlgError:
            AtA_inv = np.linalg.pinv(AtA)
        leverage = np.array([float(A[i] @ AtA_inv @ A[i]) for i in range(A.shape[0])])
        n_observed = np.sum(observed_mask, axis=(1, 2)).astype(float)
        sample_rss = np.array([
            float(np.sum(np.square((tensor[i] - reconstruction[i])[observed_mask[i]])))
            for i in range(tensor.shape[0])
        ])
        sample_rmse = np.sqrt(sample_rss / np.maximum(n_observed, 1.0))
        lev_z = _robust_zscore(leverage)
        rmse_z = _robust_zscore(sample_rmse)
        rss_z = _robust_zscore(sample_rss)
        return pd.DataFrame({
            "SampleID": sample_ids,
            "Leverage": leverage,
            "SampleRSS": sample_rss,
            "SampleRMSE": sample_rmse,
            "Leverage_Z": lev_z,
            "RMSE_Z": rmse_z,
            "RSS_Z": rss_z,
            "Is_Outlier": (np.abs(lev_z) > 3.0) | (np.abs(rmse_z) > 3.0),
        })

    @staticmethod
    def _ordered_component_frames(
        factors: list[np.ndarray],
        sample_ids: list[str],
        em_axis: np.ndarray,
        ex_axis: np.ndarray,
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        rank = factors[0].shape[1]
        component_names = [f"Component {i+1}" for i in range(rank)]
        a_scores = pd.DataFrame(factors[0], index=sample_ids, columns=component_names)
        b_em = pd.DataFrame(factors[1], index=em_axis, columns=component_names)
        c_ex = pd.DataFrame(factors[2], index=ex_axis, columns=component_names)
        return a_scores, b_em, c_ex

    @staticmethod
    def _mean_component_surfaces(
        a_scores: pd.DataFrame,
        b_em: pd.DataFrame,
        c_ex: pd.DataFrame,
        em_axis: np.ndarray,
        ex_axis: np.ndarray,
    ) -> list[pd.DataFrame]:
        frames = []
        for idx, column in enumerate(a_scores.columns):
            mean_score = float(np.nanmean(a_scores.iloc[:, idx].to_numpy(dtype=float)))
            surface = mean_score * np.outer(b_em.iloc[:, idx].to_numpy(dtype=float), c_ex.iloc[:, idx].to_numpy(dtype=float))
            frames.append(pd.DataFrame(surface, index=em_axis, columns=ex_axis))
        return frames

    @staticmethod
    def perform_pca(
        datasets: List[EEMDataset],
        scope: AnalysisScope,
        n_components: int = 3,
        scaling: str = "autoscale",
    ) -> Dict:
        prepared = AdvancedAnalyzer.prepare_scope_tensor(datasets, scope)
        x, flat_support = AdvancedAnalyzer._flatten_common_support(prepared)
        em_axis = prepared["em_axis"]
        ex_axis = prepared["ex_axis"]
        sample_ids = prepared["sample_ids"]
        if x.shape[1] < 2:
            raise ValueError("PCA requires at least two common valid wavelength variables.")
        if scaling == "autoscale":
            scaler = StandardScaler()
            x_scaled = scaler.fit_transform(x)
        elif scaling == "pareto":
            mean = x.mean(axis=0)
            std = np.sqrt(np.std(x, axis=0, ddof=1))
            std[std == 0] = 1.0
            x_scaled = (x - mean) / std
        else:
            x_scaled = x
        pca = PCA(n_components=min(n_components, x_scaled.shape[0], x_scaled.shape[1]))
        scores = pca.fit_transform(x_scaled)
        reconstructed = pca.inverse_transform(scores)
        residuals = x_scaled - reconstructed
        q_residuals = np.sum(np.square(residuals), axis=1)
        variances = np.maximum(pca.explained_variance_, 1e-12)
        t2 = np.sum(np.square(scores) / variances, axis=1)
        outliers = pd.DataFrame(
            {
                "SampleID": sample_ids,
                "Hotelling_T2": t2,
                "Q_Residual": q_residuals,
                "T2_Z": _robust_zscore(t2),
                "Q_Z": _robust_zscore(q_residuals),
                "FlagMethod": "robust_zscore_screening",
            }
        )
        outliers["Is_Outlier"] = (outliers["T2_Z"].abs() > 3.0) | (outliers["Q_Z"].abs() > 3.0)
        return {
            "scores": pd.DataFrame(scores, index=sample_ids, columns=[f"PC{i+1}" for i in range(scores.shape[1])]),
            "loadings": AdvancedAnalyzer._rehydrate_loadings(pca.components_, em_axis, ex_axis, flat_support),
            "eigenvalues": pca.explained_variance_,
            "explained_variance": pca.explained_variance_ratio_,
            "explained_variance_ratio": pca.explained_variance_ratio_,
            "cumulative_explained_variance": np.cumsum(pca.explained_variance_ratio_),
            "hotelling_t2": t2,
            "q_residuals": q_residuals,
            "outliers": outliers.sort_values(["Is_Outlier", "Q_Residual", "Hotelling_T2"], ascending=[False, False, False]),
            "ref_em": em_axis,
            "ref_ex": ex_axis,
            "support_mask": AdvancedAnalyzer._support_frame(prepared["common_support"], em_axis, ex_axis),
            "support_qc": AdvancedAnalyzer._support_qc(prepared),
        }

    @staticmethod
    def perform_feature_pca(
        features_df: pd.DataFrame,
        n_components: int = 3,
        scaling: str = "autoscale",
    ) -> Dict:
        if features_df is None or features_df.empty:
            raise ValueError("Feature-based PCA requires a non-empty feature table.")
        numeric_df = features_df.select_dtypes(include=[np.number]).replace([np.inf, -np.inf], np.nan).dropna(axis=1, how="all").fillna(0.0)
        if numeric_df.shape[1] < 2:
            raise ValueError("Feature-based PCA requires at least two numeric feature columns.")
        sample_ids = numeric_df.index.tolist()
        feature_names = numeric_df.columns.tolist()
        x = numeric_df.to_numpy(dtype=float)
        if scaling == "autoscale":
            scaler = StandardScaler()
            x_scaled = scaler.fit_transform(x)
        elif scaling == "pareto":
            mean = x.mean(axis=0)
            std = np.sqrt(np.std(x, axis=0, ddof=1))
            std[std == 0] = 1.0
            x_scaled = (x - mean) / std
        else:
            x_scaled = x
        pca = PCA(n_components=min(n_components, x_scaled.shape[0], x_scaled.shape[1]))
        scores = pca.fit_transform(x_scaled)
        reconstructed = pca.inverse_transform(scores)
        residuals = x_scaled - reconstructed
        q_residuals = np.sum(np.square(residuals), axis=1)
        variances = np.maximum(pca.explained_variance_, 1e-12)
        t2 = np.sum(np.square(scores) / variances, axis=1)
        outliers = pd.DataFrame(
            {
                "SampleID": sample_ids,
                "Hotelling_T2": t2,
                "Q_Residual": q_residuals,
                "T2_Z": _robust_zscore(t2),
                "Q_Z": _robust_zscore(q_residuals),
                "FlagMethod": "robust_zscore_screening",
            }
        )
        outliers["Is_Outlier"] = (outliers["T2_Z"].abs() > 3.0) | (outliers["Q_Z"].abs() > 3.0)
        feature_loadings = []
        for i in range(pca.components_.shape[0]):
            loading_series = pd.Series(pca.components_[i], index=feature_names, name=f"PC{i+1}")
            feature_loadings.append({"feature_names": feature_names, "values": pca.components_[i].tolist(), "pc": f"PC{i+1}"})
        return {
            "scores": pd.DataFrame(scores, index=sample_ids, columns=[f"PC{i+1}" for i in range(scores.shape[1])]),
            "loadings": [],
            "feature_loadings": feature_loadings,
            "eigenvalues": pca.explained_variance_,
            "explained_variance": pca.explained_variance_ratio_,
            "explained_variance_ratio": pca.explained_variance_ratio_,
            "cumulative_explained_variance": np.cumsum(pca.explained_variance_ratio_),
            "hotelling_t2": t2,
            "q_residuals": q_residuals,
            "outliers": outliers.sort_values(["Is_Outlier", "Q_Residual", "Hotelling_T2"], ascending=[False, False, False]),
            "pca_mode": "feature",
            "feature_names": feature_names,
        }

    @staticmethod
    def perform_hca(
        datasets: List[EEMDataset],
        scope: AnalysisScope,
        mode: str = "spectral",
        features_df: Optional[pd.DataFrame] = None,
        method: str = "average",
        metric: str = "correlation",
        scaling: str = "autoscale",
    ) -> Dict:
        if mode == "feature":
            if features_df is None or features_df.empty:
                raise ValueError("Feature-based HCA requires a non-empty feature table.")
            labels = features_df.index.tolist()
            matrix = features_df.to_numpy(dtype=float)
            column_labels = features_df.columns.tolist()
            matrix = AdvancedAnalyzer._scale_feature_matrix(matrix, scaling)
        else:
            prepared = AdvancedAnalyzer.prepare_scope_tensor(datasets, scope)
            matrix, flat_support = AdvancedAnalyzer._flatten_common_support(prepared)
            labels = prepared["sample_ids"]
            column_labels = AdvancedAnalyzer._support_labels(prepared["ex_axis"], prepared["em_axis"], flat_support)
        if method == "ward" and metric != "euclidean":
            raise ValueError("Ward linkage is only valid with Euclidean distance.")
        z = linkage(matrix, method=method, metric=metric)
        return {
            "linkage": z,
            "labels": labels,
            "matrix": matrix,
            "column_labels": column_labels,
            "dendrogram": AdvancedAnalyzer._dendrogram_payload(z, labels),
            "scaling": scaling if mode == "feature" else "none",
        }

    @staticmethod
    def _scale_feature_matrix(matrix: np.ndarray, scaling: str) -> np.ndarray:
        if scaling == "autoscale":
            scaler = StandardScaler()
            return scaler.fit_transform(matrix)
        if scaling == "pareto":
            mean = np.mean(matrix, axis=0)
            std = np.sqrt(np.std(matrix, axis=0, ddof=1))
            std[~np.isfinite(std) | (std == 0)] = 1.0
            return (matrix - mean) / std
        return matrix

    @staticmethod
    def _dendrogram_payload(linkage_matrix: np.ndarray, labels: list[str]) -> Dict[str, object]:
        layout = dendrogram(linkage_matrix, labels=labels, no_plot=True)
        traces = []
        for icoord, dcoord in zip(layout.get("icoord", []), layout.get("dcoord", [])):
            traces.append(
                {
                    "x": [float(value) for value in icoord],
                    "y": [float(value) for value in dcoord],
                    "type": "scatter",
                    "mode": "lines",
                    "line": {"color": "#264653", "width": 2},
                    "hoverinfo": "skip",
                }
            )
        tickvals = [5.0 + 10.0 * index for index in range(len(layout.get("ivl", [])))]
        return {
            "traces": traces,
            "tickvals": tickvals,
            "ticktext": [str(item) for item in layout.get("ivl", [])],
        }

    @staticmethod
    def calculate_correlations(batch_results_df: pd.DataFrame, parafac_scores: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        if batch_results_df is None or batch_results_df.empty:
            return pd.DataFrame()
        numeric = batch_results_df.select_dtypes(include=[np.number]).copy()
        if parafac_scores is not None and not parafac_scores.empty:
            base = batch_results_df.set_index("SampleID", drop=True) if "SampleID" in batch_results_df.columns else numeric
            numeric = base.select_dtypes(include=[np.number]).join(parafac_scores, how="inner")
        return numeric.corr()

    @staticmethod
    def generate_auto_interpretation(batch_results_df: pd.DataFrame) -> List[str]:
        if batch_results_df is None or batch_results_df.empty:
            return ["No data available."]
        insights = []
        hix_col = "HIX_Ohno2002" if "HIX_Ohno2002" in batch_results_df.columns else "HIX_Zsolnay1999" if "HIX_Zsolnay1999" in batch_results_df.columns else None
        if hix_col == "HIX_Ohno2002":
            mean_hix = float(batch_results_df[hix_col].mean())
            if mean_hix > 0.9:
                insights.append(f"High humification: mean HIX(Ohno2002)={mean_hix:.2f}.")
            elif mean_hix > 0.6:
                insights.append(f"Moderate humification: mean HIX(Ohno2002)={mean_hix:.2f}.")
            else:
                insights.append(f"Low humification: mean HIX(Ohno2002)={mean_hix:.2f}.")
        elif hix_col == "HIX_Zsolnay1999":
            mean_hix = float(batch_results_df[hix_col].mean())
            if mean_hix > 10:
                insights.append(f"High humification: mean HIX(Zsolnay1999)={mean_hix:.2f}.")
            elif mean_hix > 4:
                insights.append(f"Moderate humification: mean HIX(Zsolnay1999)={mean_hix:.2f}.")
            else:
                insights.append(f"Low humification: mean HIX(Zsolnay1999)={mean_hix:.2f}.")
        if "BIX" in batch_results_df.columns:
            mean_bix = float(batch_results_df["BIX"].mean())
            if mean_bix > 1.0:
                insights.append(f"Strong autochthonous contribution: mean BIX={mean_bix:.2f}.")
            elif mean_bix > 0.8:
                insights.append(f"Moderate autochthonous contribution: mean BIX={mean_bix:.2f}.")
            else:
                insights.append(f"Low autochthonous contribution: mean BIX={mean_bix:.2f}.")
        if "FI" in batch_results_df.columns:
            mean_fi = float(batch_results_df["FI"].mean())
            if mean_fi >= 1.8:
                insights.append(f"Predominantly microbial/autochthonous DOM source: mean FI={mean_fi:.2f} (McKnight et al. 2001; Cory & McKnight 2005).")
            elif mean_fi >= 1.4:
                insights.append(f"Mixed microbial and terrestrial DOM sources: mean FI={mean_fi:.2f} (McKnight et al. 2001; Cory & McKnight 2005).")
            else:
                insights.append(f"Predominantly terrestrial/allochthonous DOM source: mean FI={mean_fi:.2f} (McKnight et al. 2001; Cory & McKnight 2005).")
        return insights

    @staticmethod
    def identify_components(
        em_loadings: pd.DataFrame,
        ex_loadings: pd.DataFrame,
        ex_tolerance: float = 30.0,
        em_tolerance: float = 40.0,
    ) -> pd.DataFrame:
        standards = {
            "Peak_B (Tyrosine)": {"ex": 275.0, "em": 310.0},
            "Peak_T (Tryptophan)": {"ex": 275.0, "em": 340.0},
            "Peak_A (Humic-like)": {"ex": 260.0, "em": 420.0},
            "Peak_M (Marine Humic)": {"ex": 312.0, "em": 400.0},
            "Peak_C (Humic-like)": {"ex": 350.0, "em": 450.0},
        }
        rows = []
        for col in em_loadings.columns:
            em_max = float(em_loadings[col].idxmax())
            ex_max = float(ex_loadings[col].idxmax())
            best_match = "Unknown"
            best_dist = np.inf
            best_within_tolerance = False
            for name, coords in standards.items():
                ex_diff = abs(coords["ex"] - ex_max)
                em_diff = abs(coords["em"] - em_max)
                dist = float(np.sqrt((ex_diff / ex_tolerance) ** 2 + (em_diff / em_tolerance) ** 2))
                within = ex_diff <= ex_tolerance and em_diff <= em_tolerance
                if dist < best_dist:
                    best_match = name
                    best_dist = dist
                    best_within_tolerance = within
            if best_within_tolerance:
                identity = f"Tentative: {best_match}"
            elif best_dist <= 2.0:
                identity = f"Possible: {best_match} (marginal match)"
            else:
                identity = f"Unknown (nearest reference: {best_match})"
            rows.append(
                {
                    "Component": col,
                    "Ex_Max": ex_max,
                    "Em_Max": em_max,
                    "Likely_Identity": identity,
                    "Normalized_Distance": round(best_dist, 3),
                }
            )
        return pd.DataFrame(rows)

    @staticmethod
    def _warn_scatter_contamination(tensor: np.ndarray, em_axis: np.ndarray, ex_axis: np.ndarray) -> None:
        em_grid, ex_grid = np.meshgrid(em_axis, ex_axis, indexing="ij")
        rayleigh_1st = np.abs(em_grid - ex_grid) < 15.0
        rayleigh_2nd = np.abs(em_grid - 2 * ex_grid) < 15.0
        scatter_zone = rayleigh_1st | rayleigh_2nd
        mean_slab = np.nanmean(tensor, axis=0)
        scatter_values = mean_slab[scatter_zone]
        if len(scatter_values) > 0 and np.nanmean(scatter_values > 0) > 0.5:
            non_scatter_values = mean_slab[~scatter_zone]
            scatter_median = float(np.nanmedian(scatter_values[scatter_values > 0])) if np.any(scatter_values > 0) else 0.0
            signal_median = float(np.nanmedian(non_scatter_values[non_scatter_values > 0])) if np.any(non_scatter_values > 0) else 1.0
            if signal_median > 0 and scatter_median / signal_median > 2.0:
                logger.warning(
                    "PARAFAC input tensor shows elevated intensities along Rayleigh/Raman scatter "
                    "diagonals (scatter median %.1f vs signal median %.1f). This may produce artifact "
                    "components. Ensure scatter removal was applied before importing data into SmartEEM.",
                    scatter_median,
                    signal_median,
                )

    @staticmethod
    def perform_parafac(
        datasets: List[EEMDataset],
        scope: AnalysisScope,
        rank: int = 3,
        n_starts: int = 10,
        random_state: int = 42,
        split_half_repeats: int = 0,
        progress_callback=None,
    ) -> Dict:
        prepared = AdvancedAnalyzer.prepare_scope_tensor(datasets, scope)
        tensor = prepared["tensor"]
        observed_mask = prepared["observed_mask"]
        em_axis = prepared["em_axis"]
        ex_axis = prepared["ex_axis"]
        sample_ids = prepared["sample_ids"]
        AdvancedAnalyzer._warn_scatter_contamination(tensor, em_axis, ex_axis)
        if rank < 1:
            raise ValueError("PARAFAC rank must be at least 1.")
        if rank >= tensor.shape[0]:
            raise ValueError("PARAFAC rank must be smaller than the number of samples.")
        best_factors = None
        best_reconstruction = None
        best_error = np.inf
        starts: list[Dict[str, object]] = []
        for start in range(n_starts):
            if progress_callback is not None:
                progress_callback(start + 1, n_starts + max(split_half_repeats, 0) + 1, f"PARAFAC random start {start + 1} / {n_starts}")
            factors, reconstruction, rss = AdvancedAnalyzer._parafac_fit(
                tensor,
                observed_mask,
                rank=rank,
                random_state=random_state + start,
                n_iter_max=500,
            )
            starts.append({"start": start + 1, "factors": factors, "rss": rss})
            if rss < best_error:
                best_error = rss
                best_factors = factors
                best_reconstruction = reconstruction
        if best_factors is None or best_reconstruction is None:
            raise RuntimeError("PARAFAC decomposition failed for all random starts.")
        reconstruction = best_reconstruction
        rss = AdvancedAnalyzer._masked_rss(tensor, reconstruction, observed_mask)
        tss_uncentered = AdvancedAnalyzer._masked_tss(tensor, observed_mask)
        tss_centered = AdvancedAnalyzer._masked_tss_centered(tensor, observed_mask)
        r2 = 1.0 - (rss / tss_uncentered) if tss_uncentered else np.nan
        r2_centered = 1.0 - (rss / tss_centered) if tss_centered else np.nan
        a_scores, b_em, c_ex = AdvancedAnalyzer._ordered_component_frames(best_factors, sample_ids, em_axis, ex_axis)
        split_half_scores, split_half_tcc_em, split_half_tcc_ex = AdvancedAnalyzer._split_half_consistency(
            tensor,
            observed_mask,
            rank,
            split_half_repeats,
            random_state,
            progress_callback=progress_callback,
            progress_offset=n_starts,
            progress_total=max(n_starts + max(split_half_repeats, 0), 1),
        )
        split_half = float(np.nanmean(split_half_scores)) if len(split_half_scores) else np.nan
        has_missing = bool(np.any(~observed_mask))
        missing_fraction = float(1.0 - np.mean(observed_mask))
        if has_missing and missing_fraction > 0.3:
            corcondia = np.nan
            corcondia_note = (
                f"CORCONDIA not computed: {missing_fraction:.1%} of tensor entries are missing/masked. "
                "Filling missing values with model reconstruction would severely overestimate core "
                "consistency (Bro & Kiers, 2003). Use split-half consistency as the primary validation metric."
            )
            logger.warning("CORCONDIA skipped due to %.1f%% missing entries.", missing_fraction * 100)
        else:
            corcondia = AdvancedAnalyzer._corcondia(tensor, best_factors, observed_mask=observed_mask)
            corcondia_note = (
                "CORCONDIA computed on complete data."
                if not has_missing
                else f"Missing entries ({missing_fraction:.1%}) were filled with model reconstruction before "
                     "CORCONDIA computation. This may moderately overestimate core consistency (Bro & Kiers, 2003)."
            )
        component_peaks = pd.DataFrame(
            [
                {
                    "Component": column,
                    "Em_Max": float(b_em[column].idxmax()),
                    "Ex_Max": float(c_ex[column].idxmax()),
                    "Em_Loading_Max": float(b_em[column].max()),
                    "Ex_Loading_Max": float(c_ex[column].max()),
                }
                for column in a_scores.columns
            ]
        )
        component_reconstructed = AdvancedAnalyzer._mean_component_surfaces(a_scores, b_em, c_ex, em_axis, ex_axis)
        sample_diagnostics = AdvancedAnalyzer._sample_diagnostics(
            tensor, reconstruction, observed_mask, a_scores, sample_ids,
        )
        return {
            "rank": rank,
            "A_scores": a_scores,
            "B_em": b_em,
            "C_ex": c_ex,
            "r2": r2,
            "r2_centered": r2_centered,
            "r2_note": "r2: 1−RSS/Σx² (uncentered, standard for non-negative PARAFAC); "
                       "r2_centered: 1−RSS/Σ(x−x̄)² (classical R², Bro 1997).",
            "residual_norm": rss,
            "split_half_consistency": split_half,
            "split_half_scores": split_half_scores,
            "split_half_tcc_em": split_half_tcc_em,
            "split_half_tcc_ex": split_half_tcc_ex,
            "sample_diagnostics": sample_diagnostics,
            "random_start_summary": AdvancedAnalyzer._random_start_summary(starts, best_factors),
            "validation_summary": AdvancedAnalyzer._validation_summary(
                rank,
                r2,
                r2_centered,
                corcondia,
                corcondia_note,
                split_half,
                float(np.nanmean(split_half_tcc_em)) if split_half_tcc_em else np.nan,
                float(np.nanmean(split_half_tcc_ex)) if split_half_tcc_ex else np.nan,
                prepared["support_fraction"],
                prepared["observed_fraction_by_sample"],
            ),
            "component_similarity": AdvancedAnalyzer._component_similarity(b_em, c_ex),
            "component_peaks": component_peaks,
            "corcondia": corcondia,
            "corcondia_note": corcondia_note,
            "identifications": AdvancedAnalyzer.identify_components(b_em, c_ex),
            "component_reconstructed": component_reconstructed,
            "reconstructed_mean": pd.DataFrame(
                np.nanmean(reconstruction, axis=0),
                index=em_axis,
                columns=ex_axis,
            ),
            "support_mask": AdvancedAnalyzer._support_frame(prepared["common_support"], em_axis, ex_axis),
            "support_qc": AdvancedAnalyzer._support_qc(prepared),
        }

    @staticmethod
    def _split_half_consistency(
        tensor: np.ndarray,
        observed_mask: np.ndarray,
        rank: int,
        repeats: int,
        random_state: int,
        progress_callback=None,
        progress_offset: int = 0,
        progress_total: int = 1,
    ) -> tuple[list[float], list[float], list[float]]:
        """Split-half validation with separate Em/Ex TCC (Murphy et al. 2013).

        Returns ``(mean_tcc_scores, tcc_em_scores, tcc_ex_scores)`` where each
        list has one entry per repeat.
        """
        half_size = tensor.shape[0] // 2
        if tensor.shape[0] < 4 or repeats <= 0 or rank >= half_size:
            return [], [], []
        rng = np.random.default_rng(random_state)
        scores: list[float] = []
        em_scores: list[float] = []
        ex_scores: list[float] = []
        for repeat in range(repeats):
            if progress_callback is not None:
                progress_callback(progress_offset + repeat + 1, progress_total, f"Split-half validation {repeat + 1} / {repeats}")
            indices = np.arange(tensor.shape[0])
            rng.shuffle(indices)
            mid = len(indices) // 2
            halves = [indices[:mid], indices[mid:]]
            factors = []
            for offset, half in enumerate(halves):
                fac, _, _ = AdvancedAnalyzer._parafac_fit(
                    tensor[half],
                    observed_mask[half],
                    rank=rank,
                    random_state=random_state + repeat + offset,
                    n_iter_max=300,
                )
                factors.append(fac)
            em1, ex1 = factors[0][1], factors[0][2]
            em2, ex2 = factors[1][1], factors[1][2]
            _, _, mean_tcc, tcc_em, tcc_ex = AdvancedAnalyzer._component_alignment(em1, ex1, em2, ex2)
            scores.append(float(np.nanmean(mean_tcc)))
            em_scores.append(float(np.nanmean(tcc_em)))
            ex_scores.append(float(np.nanmean(tcc_ex)))
        return scores, em_scores, ex_scores

    @staticmethod
    def _component_similarity(em_loadings: pd.DataFrame, ex_loadings: pd.DataFrame) -> pd.DataFrame:
        em = em_loadings.to_numpy(dtype=float)
        ex = ex_loadings.to_numpy(dtype=float)
        tcc_em = AdvancedAnalyzer._tucker_congruence_matrix(em, em)
        tcc_ex = AdvancedAnalyzer._tucker_congruence_matrix(ex, ex)
        similarity = (tcc_em + tcc_ex) / 2.0
        return pd.DataFrame(similarity, index=em_loadings.columns, columns=em_loadings.columns)


def _robust_zscore(values: np.ndarray) -> np.ndarray:
    median = np.median(values)
    mad = np.median(np.abs(values - median))
    if mad == 0:
        return np.zeros_like(values, dtype=float)
    return 0.6745 * (values - median) / mad
