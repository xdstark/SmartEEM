from __future__ import annotations

import base64
import json
import os
import tempfile
import textwrap
from datetime import datetime
from typing import Dict, Iterable, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from fpdf import FPDF

from core.models import EEMDataset


class ReportGenerator:
    @staticmethod
    def generate_html_report(
        datasets: Iterable[EEMDataset],
        batch_results_df: Optional[pd.DataFrame],
        scope_label: str,
        processing_summary: Dict,
        pca_res: Optional[Dict] = None,
        parafac_res: Optional[Dict] = None,
        stern_volmer_res: Optional[Dict] = None,
        report_options: Optional[Dict] = None,
    ) -> bytes:
        datasets = list(datasets)
        report_options = report_options or {}
        sections = set(report_options.get("sections", ["feature_summary", "pca", "parafac", "stern_volmer"]))
        include_tables = bool(report_options.get("include_tables", True))
        include_figures = bool(report_options.get("include_figures", True))

        html = [
            "<!doctype html><html><head><meta charset='utf-8'>",
            "<title>SmartEEM Report</title>",
            "<style>",
            "body{font-family:Arial,sans-serif;margin:24px;color:#1f2937;line-height:1.55;}",
            "h1,h2,h3{margin:0 0 12px 0;color:#0f172a;}",
            "h1{font-size:28px;} h2{font-size:22px;margin-top:28px;} h3{font-size:18px;margin-top:20px;}",
            ".meta{background:#f8fafc;border:1px solid #dbeafe;border-radius:10px;padding:16px;margin-bottom:20px;}",
            ".block{margin:20px 0;}",
            ".caption{font-size:14px;font-weight:700;margin:8px 0 18px 0;}",
            ".toolbar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:8px 0 10px 0;}",
            ".toolbar input,.toolbar select{padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;}",
            ".download{display:inline-block;padding:6px 10px;background:#1d4ed8;color:white;text-decoration:none;border-radius:6px;font-size:13px;}",
            ".download.secondary{background:#475569;}",
            "table{border-collapse:collapse;width:100%;font-size:13px;margin:12px 0 18px 0;}",
            "th,td{border:1px solid #cbd5e1;padding:6px 8px;text-align:left;vertical-align:top;}",
            "th{background:#e2e8f0;}",
            "img{max-width:100%;height:auto;border:1px solid #cbd5e1;border-radius:8px;background:white;display:block;}",
            ".plotly-figure{width:100%;min-height:420px;border:1px solid #cbd5e1;border-radius:8px;background:white;}",
            "details{margin:10px 0;} summary{cursor:pointer;font-weight:700;}",
            "</style><script src='https://cdn.plot.ly/plotly-2.35.2.min.js'></script></head><body>",
            "<h1>SmartEEM Analysis Report</h1>",
            f"<div class='meta'><div><strong>Generated:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</div>",
            f"<div><strong>Samples:</strong> {len(datasets)}</div>",
            f"<div><strong>Analysis scope:</strong> {scope_label}</div>",
            f"<div><strong>Processing summary:</strong> {processing_summary}</div></div>",
        ]

        if "feature_summary" in sections and batch_results_df is not None and not batch_results_df.empty:
            html.append("<h2>Feature Summary</h2>")
            if include_tables:
                preview = batch_results_df.head(20).copy()
                html.append(_frame_to_html(preview, "Table. Batch-derived fluorescence descriptors including indices, peaks, and FRI metrics.", "feature_table", "feature_summary.csv"))
            if include_figures:
                html.append(_plotly_figure_html(_heatmap_figure(batch_results_df, "Batch-Derived Feature Heatmap"), "Figure. Heatmap overview of batch-derived fluorescence descriptors.", "feature_heatmap.png", "feature_heatmap"))

        if "pca" in sections and pca_res:
            html.append("<h2>PCA Summary</h2>")
            if include_tables:
                html.append(_frame_to_html(pca_res["scores"].head(20).round(4), "Table. PCA score coordinates for each analyzed sample.", "pca_scores", "pca_scores.csv"))
                if not pca_res["outliers"].empty:
                    html.append(_frame_to_html(pca_res["outliers"].round(4), "Table. Outlier diagnostics based on Hotelling T2 and Q residuals.", "pca_outliers", "pca_outliers.csv"))
            if include_figures:
                html.append(_plotly_figure_html(_pca_scree_figure(pca_res), "Figure. PCA scree plot with cumulative explained variance.", "pca_scree.png", "pca_scree"))
                html.append(_plotly_figure_html(_pca_scores_figure(pca_res["scores"]), "Figure. PCA score scatter plot for the first two principal components.", "pca_scores.png", "pca_scores"))

        if "parafac" in sections and parafac_res:
            html.append("<h2>PARAFAC Summary</h2>")
            html.append(
                f"<div class='block'><strong>Rank:</strong> {parafac_res.get('rank')} | "
                f"<strong>R² (uncentered):</strong> {parafac_res.get('r2'):.4f} | "
                f"<strong>R² (centered):</strong> {parafac_res.get('r2_centered', np.nan):.4f} | "
                f"<strong>Core consistency:</strong> {parafac_res.get('corcondia', np.nan):.2f} | "
                f"<strong>Split-half consistency:</strong> {parafac_res.get('split_half_consistency'):.4f}</div>"
            )
            if parafac_res.get("corcondia_note"):
                html.append(f"<div class='block' style='font-size:13px;color:#6b7280;'>{parafac_res['corcondia_note']}</div>")
            if include_tables:
                if parafac_res.get("validation_summary") is not None:
                    html.append(_frame_to_html(parafac_res["validation_summary"], "Table. PARAFAC validation summary including observed-entry R², core consistency, split-half TCC, and common support coverage.", "parafac_validation_summary", "parafac_validation_summary.csv"))
                if parafac_res.get("random_start_summary") is not None:
                    html.append(_frame_to_html(parafac_res["random_start_summary"], "Table. Random-start convergence diagnostics for the fitted PARAFAC model.", "parafac_random_starts", "parafac_random_start_summary.csv"))
                html.append(_frame_to_html(parafac_res["identifications"], "Table. Tentative identity assignments for each resolved PARAFAC component.", "parafac_identifications", "parafac_identifications.csv"))
                html.append(_frame_to_html(parafac_res["component_peaks"], "Table. Peak positions and maxima for each resolved PARAFAC component.", "parafac_component_peaks", "parafac_component_peaks.csv"))
                html.append(_frame_to_html(parafac_res["A_scores"].reset_index(names="SampleID").round(4), "Table. PARAFAC sample scores for each resolved component.", "parafac_scores", "parafac_scores.csv"))
                if parafac_res.get("sample_diagnostics") is not None:
                    html.append(_frame_to_html(parafac_res["sample_diagnostics"].round(4), "Table. Per-sample leverage and residual diagnostics for PARAFAC outlier screening (Murphy et al. 2013).", "parafac_sample_diagnostics", "parafac_sample_diagnostics.csv"))
                html.append(_frame_to_html(parafac_res["component_similarity"].round(4), "Table. Pairwise similarity matrix among resolved PARAFAC components.", "parafac_similarity", "parafac_similarity.csv"))
            if include_figures:
                html.append(_plotly_figure_html(_parafac_scores_figure(parafac_res["A_scores"]), "Figure. PARAFAC sample score distribution for the first two resolved components.", "parafac_scores.png", "parafac_scores"))
                html.append(_plotly_figure_html(_loading_figure(parafac_res["B_em"], "Emission loading profiles", "Emission (nm)"), "Figure. Emission loading profiles for the resolved PARAFAC components.", "parafac_emission_loadings.png", "parafac_emission"))
                html.append(_plotly_figure_html(_loading_figure(parafac_res["C_ex"], "Excitation loading profiles", "Excitation (nm)"), "Figure. Excitation loading profiles for the resolved PARAFAC components.", "parafac_excitation_loadings.png", "parafac_excitation"))
                html.append(_plotly_figure_html(_surface_figure(parafac_res["reconstructed_mean"], "PARAFAC Mean Three-Dimensional Reconstruction"), "Figure. Three-dimensional mean reconstruction of the PARAFAC model across all resolved components.", "parafac_reconstructed_mean_surface.png", "parafac_surface_mean"))
                for idx, component_frame in enumerate(parafac_res.get("component_reconstructed", [])[:3], start=1):
                    html.append(_plotly_figure_html(_heatmap_figure(component_frame, f'PARAFAC Component {idx} Reconstruction Heatmap'), f"Figure. Heatmap of PARAFAC component {idx} reconstruction.", f"parafac_component_{idx}_heatmap.png", f"parafac_component_{idx}_heatmap"))
                    html.append(_plotly_figure_html(_surface_figure(component_frame, f'PARAFAC Component {idx} Three-Dimensional Reconstruction'), f"Figure. Three-dimensional reconstruction surface of PARAFAC component {idx}.", f"parafac_component_{idx}_surface.png", f"parafac_component_{idx}_surface"))

        if "stern_volmer" in sections and stern_volmer_res:
            html.append("<h2>Stern-Volmer Summary</h2>")
            html.append(
                f"<div class='block'><strong>Fit mode:</strong> {stern_volmer_res.get('FitMode', 'stern_volmer')} | "
                f"<strong>Response metric:</strong> {stern_volmer_res.get('ResponseMetric', 'Intensity')}</div>"
            )
            if stern_volmer_res.get("MethodNote"):
                html.append(f"<div class='block'><strong>Method note:</strong> {stern_volmer_res.get('MethodNote')}</div>")
            if include_tables:
                html.append(_frame_to_html(stern_volmer_res["ModelComparison"].round(4), "Table. Model comparison across fitted Stern-Volmer formulations.", "sv_model_comparison", "stern_volmer_model_comparison.csv"))
            if include_figures:
                html.append(_plotly_figure_html(_stern_volmer_figure(stern_volmer_res), "Figure. Stern-Volmer fit of the best-ranked model against observed fluorescence response.", "stern_volmer_fit.png", "stern_volmer_fit"))

        html.append(_table_controls_script())
        html.append("</body></html>")
        return "".join(html).encode("utf-8")

    @staticmethod
    def generate_pdf_report(
        datasets: Iterable[EEMDataset],
        batch_results_df: Optional[pd.DataFrame],
        scope_label: str,
        processing_summary: Dict,
        pca_res: Optional[Dict] = None,
        parafac_res: Optional[Dict] = None,
        stern_volmer_res: Optional[Dict] = None,
        report_options: Optional[Dict] = None,
    ) -> bytes:
        datasets = list(datasets)
        report_options = report_options or {}
        sections = set(report_options.get("sections", ["feature_summary", "pca", "parafac", "stern_volmer"]))
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=12)
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 20)
        pdf.cell(0, 12, "SmartEEM Analysis Report", ln=True, align="C")
        pdf.set_font("Helvetica", "", 11)
        pdf.cell(0, 8, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ln=True, align="C")
        pdf.ln(8)
        _write_wrapped_block(pdf, f"Samples: {len(datasets)}\nAnalysis scope: {scope_label}", 7)
        processing_lines = ["Processing summary:"]
        for key, value in processing_summary.items():
            processing_lines.append(f"- {key}: {value}")
        _write_wrapped_block(pdf, "\n".join(processing_lines), 7)

        if "feature_summary" in sections and batch_results_df is not None and not batch_results_df.empty:
            pdf.ln(5)
            pdf.set_font("Helvetica", "B", 14)
            pdf.cell(0, 8, "Feature Summary", ln=True)
            pdf.set_font("Helvetica", "", 9)
            preview = batch_results_df.head(12).copy()
            preview = preview[[col for col in preview.columns if col in {"SampleID", "FI", "BIX", "HIX_Zsolnay1999", "HIX_Ohno2002", "Peak_B", "Peak_T", "Peak_C"} or col.startswith("Region_")]]
            _write_dataframe_preview(pdf, preview, line_height=5, max_chars=90)
            _insert_figure(
                pdf,
                "Figure. Heatmap overview of batch-derived fluorescence descriptors.",
                lambda figure: _draw_dataframe_heatmap(figure, batch_results_df, "Batch-Derived Feature Heatmap"),
            )

        if "pca" in sections and pca_res:
            pdf.add_page()
            pdf.set_font("Helvetica", "B", 14)
            pdf.cell(0, 8, "PCA Summary", ln=True)
            pdf.set_font("Helvetica", "", 10)
            explained = pca_res.get("explained_variance_ratio", pca_res.get("explained_variance", []))
            _write_wrapped_block(pdf, f"Explained variance: {np_round_list(explained)}", 6)
            _write_dataframe_preview(pdf, pca_res["scores"].head(10).round(4), line_height=5, max_chars=90)
            _insert_figure(
                pdf,
                "Figure. PCA scree plot with cumulative explained variance.",
                lambda figure: _draw_pca_scree(figure, pca_res),
            )
            _insert_figure(
                pdf,
                "Figure. PCA score scatter plot for the first two principal components.",
                lambda figure: _draw_pca_scores(figure, pca_res["scores"]),
            )

        if "parafac" in sections and parafac_res:
            pdf.add_page()
            pdf.set_font("Helvetica", "B", 14)
            pdf.cell(0, 8, "PARAFAC Summary", ln=True)
            pdf.set_font("Helvetica", "", 10)
            _write_wrapped_block(
                pdf,
                f"Rank: {parafac_res.get('rank')}\n"
                f"R2 (uncentered): {parafac_res.get('r2'):.4f}\n"
                f"R2 (centered): {parafac_res.get('r2_centered', np.nan):.4f}\n"
                f"Core consistency: {parafac_res.get('corcondia', np.nan):.2f}\n"
                f"Split-half consistency: {parafac_res.get('split_half_consistency'):.4f}",
                6,
            )
            _write_dataframe_preview(pdf, parafac_res["identifications"], line_height=5, max_chars=90)
            _insert_figure(
                pdf,
                "Figure. PARAFAC sample score distribution for the first two resolved components.",
                lambda figure: _draw_parafac_scores(figure, parafac_res["A_scores"]),
            )
            _insert_figure(
                pdf,
                "Figure. Emission loading profiles for the resolved PARAFAC components.",
                lambda figure: _draw_loading_lines(figure, parafac_res["B_em"], "Emission", "Emission loading profiles", "Emission (nm)"),
            )
            _insert_figure(
                pdf,
                "Figure. Excitation loading profiles for the resolved PARAFAC components.",
                lambda figure: _draw_loading_lines(figure, parafac_res["C_ex"], "Excitation", "Excitation loading profiles", "Excitation (nm)"),
            )
            if parafac_res.get("component_reconstructed"):
                _insert_figure(
                    pdf,
                    "Figure. Heatmap of the first resolved PARAFAC component reconstruction.",
                    lambda figure: _draw_dataframe_heatmap(figure, parafac_res["component_reconstructed"][0], "PARAFAC Component 1 Reconstruction"),
                )

        if "stern_volmer" in sections and stern_volmer_res:
            pdf.add_page()
            pdf.set_font("Helvetica", "B", 14)
            pdf.cell(0, 8, "Stern-Volmer Summary", ln=True)
            pdf.set_font("Helvetica", "", 10)
            _write_wrapped_block(
                pdf,
                f"Fit mode: {stern_volmer_res.get('FitMode', 'stern_volmer')}\n"
                f"Response metric: {stern_volmer_res.get('ResponseMetric', 'Intensity')}\n"
                f"Method note: {stern_volmer_res.get('MethodNote', '')}",
                6,
            )
            _write_dataframe_preview(pdf, stern_volmer_res["ModelComparison"].round(4), line_height=5, max_chars=90)
            _insert_figure(
                pdf,
                "Figure. Stern-Volmer fit of the best-ranked model against observed fluorescence response.",
                lambda figure: _draw_stern_volmer_fit(figure, stern_volmer_res),
            )

        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            pdf.output(tmp.name)
            tmp_path = tmp.name
        with open(tmp_path, "rb") as handle:
            payload = handle.read()
        os.remove(tmp_path)
        return payload


def np_round_list(values) -> list:
    return [round(float(value), 4) for value in values]


def _write_wrapped_block(pdf: FPDF, text: str, line_height: float, max_chars: int = 100) -> None:
    for line in str(text).splitlines():
        wrapped = textwrap.wrap(line, width=max_chars, break_long_words=True, break_on_hyphens=False) or [""]
        for chunk in wrapped:
            if chunk == "":
                pdf.ln(line_height)
                continue
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, line_height, chunk)


def _write_dataframe_preview(pdf: FPDF, frame: pd.DataFrame, line_height: float, max_chars: int) -> None:
    for line in frame.to_string(index=False).splitlines():
        _write_wrapped_block(pdf, line, line_height, max_chars=max_chars)


def _frame_to_html(frame: pd.DataFrame, caption: str, block_id: str, filename: str) -> str:
    formatted = frame.copy()
    for column in formatted.select_dtypes(include="number").columns:
        formatted[column] = formatted[column].map(lambda value: f"{float(value):.2f}")
    csv_data = base64.b64encode(frame.to_csv(index=False).encode("utf-8")).decode("ascii")
    return (
        f"<div class='block'>"
        f"<div class='toolbar'>"
        f"<label>Filter rows <input type='text' data-table-filter='{block_id}' placeholder='Search table'></label>"
        f"<label>Rows <select data-table-size='{block_id}'><option value='10'>10</option><option value='20' selected>20</option><option value='50'>50</option><option value='100'>100</option></select></label>"
        f"<a class='download' download='{filename}' href='data:text/csv;base64,{csv_data}'>Download CSV</a>"
        f"</div>"
        f"<div data-table-wrapper='{block_id}'>{formatted.to_html(index=False, escape=False, table_id=block_id)}</div>"
        f"<div class='caption'>{caption}</div></div>"
    )


def _figure_to_html(draw_fn, caption: str, filename: str) -> str:
    figure = plt.figure(figsize=(7.2, 4.8), dpi=160)
    try:
        draw_fn(figure)
        buffer = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
        try:
            figure.tight_layout()
            figure.savefig(buffer.name, format="png", bbox_inches="tight")
            with open(buffer.name, "rb") as handle:
                encoded = base64.b64encode(handle.read()).decode("ascii")
        finally:
            buffer.close()
            os.remove(buffer.name)
    finally:
        plt.close(figure)
    return (
        f"<div class='block'>"
        f"<div class='toolbar'><a class='download secondary' download='{filename}' href='data:image/png;base64,{encoded}'>Download PNG</a></div>"
        f"<img src='data:image/png;base64,{encoded}' alt='report figure'>"
        f"<div class='caption'>{caption}</div></div>"
    )


def _table_controls_script() -> str:
    return """
<script>
document.querySelectorAll('[data-table-wrapper]').forEach((wrapper) => {
  const table = wrapper.querySelector('table');
  if (!table) return;
  const tableId = wrapper.getAttribute('data-table-wrapper');
  const tbody = table.querySelector('tbody');
  if (!tbody) return;
  const allRows = Array.from(tbody.querySelectorAll('tr'));
  const filterInput = document.querySelector(`[data-table-filter="${tableId}"]`);
  const sizeSelect = document.querySelector(`[data-table-size="${tableId}"]`);
  const render = () => {
    const query = (filterInput?.value || '').toLowerCase();
    const size = Number(sizeSelect?.value || 20);
    let shown = 0;
    allRows.forEach((row) => {
      const matched = row.innerText.toLowerCase().includes(query);
      const visible = matched && shown < size;
      row.style.display = visible ? '' : 'none';
      if (matched) shown += 1;
    });
  };
  filterInput?.addEventListener('input', render);
  sizeSelect?.addEventListener('change', render);
  render();
});
</script>
"""


def _plotly_figure_html(figure_payload: Dict, caption: str, filename: str, block_id: str) -> str:
    json_payload = json.dumps(figure_payload, default=_json_default)
    return (
        f"<div class='block'>"
        f"<div class='toolbar'><a class='download secondary' download='{filename}.json' href='data:application/json;base64,{base64.b64encode(json_payload.encode('utf-8')).decode('ascii')}'>Download Figure JSON</a></div>"
        f"<div id='{block_id}' class='plotly-figure'></div>"
        f"<script>Plotly.newPlot('{block_id}', {json_payload}.data, {json_payload}.layout, {{responsive:true,displaylogo:false}});</script>"
        f"<div class='caption'>{caption}</div></div>"
    )


def _json_default(value):
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, pd.Index):
        return value.tolist()
    return str(value)


def _insert_figure(pdf: FPDF, caption: str, draw_fn, width: Optional[float] = None) -> None:
    width = width or (pdf.w - pdf.l_margin - pdf.r_margin - 12)
    image_height = width * (4.8 / 7.2)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as handle:
        temp_path = handle.name
    figure = plt.figure(figsize=(7.2, 4.8), dpi=160)
    try:
        draw_fn(figure)
        figure.tight_layout()
        figure.savefig(temp_path, format="png", bbox_inches="tight")
    finally:
        plt.close(figure)
    estimated_total_height = image_height + 16
    if pdf.get_y() + estimated_total_height > (pdf.h - pdf.b_margin):
        pdf.add_page()
    start_y = pdf.get_y() + 2
    pdf.image(temp_path, x=pdf.l_margin, y=start_y, w=width)
    pdf.set_y(start_y + image_height + 6)
    pdf.set_font("Helvetica", "B", 10)
    _write_wrapped_block(pdf, caption, 5, max_chars=100)
    pdf.set_font("Helvetica", "", 10)
    os.remove(temp_path)


def _draw_dataframe_heatmap(figure, frame: pd.DataFrame, title: str) -> None:
    numeric = frame.select_dtypes(include="number")
    if numeric.empty:
        axis = figure.add_subplot(111)
        axis.text(0.5, 0.5, "No numeric data available", ha="center", va="center")
        axis.axis("off")
        return
    if "SampleID" in frame.columns:
        numeric.index = frame["SampleID"].astype(str)
    axis = figure.add_subplot(111)
    image = axis.imshow(numeric.to_numpy(dtype=float), aspect="auto", cmap="viridis")
    axis.set_title(title, loc="left", fontweight="bold")
    axis.set_xticks(range(len(numeric.columns)))
    axis.set_xticklabels([str(col) for col in numeric.columns], rotation=45, ha="right", fontsize=8)
    axis.set_yticks(range(len(numeric.index)))
    axis.set_yticklabels([str(idx) for idx in numeric.index], fontsize=8)
    figure.colorbar(image, ax=axis, shrink=0.8)


def _draw_pca_scree(figure, pca_res: Dict) -> None:
    axis = figure.add_subplot(111)
    components = np.arange(1, len(pca_res["eigenvalues"]) + 1)
    axis.bar(components, pca_res["eigenvalues"], color="#4f81bd")
    axis.set_xlabel("Component")
    axis.set_ylabel("Eigenvalue")
    axis.set_title("PCA scree plot", loc="left", fontweight="bold")
    axis2 = axis.twinx()
    axis2.plot(components, np.asarray(pca_res["cumulative_explained_variance"]) * 100, color="#c0504d", marker="o")
    axis2.set_ylabel("Cumulative variance (%)")


def _draw_pca_scores(figure, scores: pd.DataFrame) -> None:
    axis = figure.add_subplot(111)
    axis.scatter(scores["PC1"], scores["PC2"], color="#1f77b4")
    for sample_id, x, y in zip(scores.index.astype(str), scores["PC1"], scores["PC2"]):
        axis.annotate(sample_id, (x, y), fontsize=7)
    axis.set_xlabel("PC1")
    axis.set_ylabel("PC2")
    axis.set_title("PCA scores", loc="left", fontweight="bold")


def _draw_parafac_scores(figure, scores: pd.DataFrame) -> None:
    axis = figure.add_subplot(111)
    columns = [column for column in scores.columns if str(column).lower() != "sampleid"]
    first = columns[0]
    second = columns[1] if len(columns) > 1 else columns[0]
    axis.scatter(scores[first], scores[second], color="#2ca02c")
    for sample_id, x, y in zip(scores.index.astype(str), scores[first], scores[second]):
        axis.annotate(sample_id, (x, y), fontsize=7)
    axis.set_xlabel(str(first))
    axis.set_ylabel(str(second))
    axis.set_title("PARAFAC sample scores", loc="left", fontweight="bold")


def _draw_loading_lines(figure, frame: pd.DataFrame, axis_name: str, title: str, xlabel: str) -> None:
    axis = figure.add_subplot(111)
    x = frame.index.to_numpy(dtype=float)
    for column in frame.columns:
        axis.plot(x, frame[column].to_numpy(dtype=float), label=str(column))
    axis.set_xlabel(xlabel)
    axis.set_ylabel("Loading")
    axis.set_title(title, loc="left", fontweight="bold")
    axis.legend(fontsize=7, ncol=2)


def _draw_stern_volmer_fit(figure, sv_res: Dict) -> None:
    axis = figure.add_subplot(111)
    x = np.asarray(sv_res["Concentration"], dtype=float)
    y = np.asarray(sv_res["Intensity"], dtype=float)
    predicted = np.asarray(sv_res["BestModel"]["Predicted"], dtype=float)
    order = np.argsort(x)
    axis.scatter(x, y, color="#1f77b4", label="Observed")
    axis.plot(x[order], predicted[order], color="#d62728", label=sv_res["BestModel"]["Model"])
    axis.set_xlabel("Quencher concentration")
    axis.set_ylabel(str(sv_res.get("ResponseMetric", "Fluorescence response")))
    axis.set_title("Best Stern-Volmer fit", loc="left", fontweight="bold")
    axis.legend(fontsize=8)


def _draw_surface3d(figure, frame: pd.DataFrame, title: str) -> None:
    axis = figure.add_subplot(111, projection="3d")
    ex = frame.columns.to_numpy(dtype=float)
    em = frame.index.to_numpy(dtype=float)
    ex_grid, em_grid = np.meshgrid(ex, em)
    axis.plot_surface(ex_grid, em_grid, frame.to_numpy(dtype=float), cmap="viridis", linewidth=0, antialiased=True)
    axis.set_xlabel("Excitation (nm)")
    axis.set_ylabel("Emission (nm)")
    axis.set_zlabel("Intensity")
    axis.set_title(title, loc="left", fontweight="bold")


def _heatmap_figure(frame: pd.DataFrame, title: str) -> Dict:
    numeric = frame.select_dtypes(include="number")
    if "SampleID" in frame.columns:
        numeric.index = frame["SampleID"].astype(str)
    return {
        "data": [
            {
                "type": "heatmap",
                "z": numeric.to_numpy(dtype=float),
                "x": [str(col) for col in numeric.columns],
                "y": [str(idx) for idx in numeric.index],
                "colorscale": "Viridis",
            }
        ],
        "layout": {"title": title},
    }


def _pca_scree_figure(pca_res: Dict) -> Dict:
    components = list(range(1, len(pca_res["eigenvalues"]) + 1))
    return {
        "data": [
            {"type": "bar", "x": components, "y": pca_res["eigenvalues"], "name": "Eigenvalue"},
            {"type": "scatter", "mode": "lines+markers", "x": components, "y": (np.asarray(pca_res["cumulative_explained_variance"]) * 100).tolist(), "name": "Cumulative variance", "yaxis": "y2"},
        ],
        "layout": {"title": "PCA scree plot", "xaxis": {"title": "Component"}, "yaxis": {"title": "Eigenvalue"}, "yaxis2": {"overlaying": "y", "side": "right", "title": "Cumulative variance (%)"}},
    }


def _pca_scores_figure(scores: pd.DataFrame) -> Dict:
    return {
        "data": [
            {"type": "scatter", "mode": "markers+text", "x": scores["PC1"], "y": scores["PC2"], "text": [str(idx) for idx in scores.index], "textposition": "top center"}
        ],
        "layout": {"title": "PCA scores", "xaxis": {"title": "PC1"}, "yaxis": {"title": "PC2"}},
    }


def _parafac_scores_figure(scores: pd.DataFrame) -> Dict:
    columns = list(scores.columns)
    first = columns[0]
    second = columns[1] if len(columns) > 1 else columns[0]
    return {
        "data": [
            {"type": "scatter", "mode": "markers+text", "x": scores[first], "y": scores[second], "text": [str(idx) for idx in scores.index], "textposition": "top center"}
        ],
        "layout": {"title": "PARAFAC sample scores", "xaxis": {"title": str(first)}, "yaxis": {"title": str(second)}},
    }


def _loading_figure(frame: pd.DataFrame, title: str, xlabel: str) -> Dict:
    x = frame.index.to_numpy(dtype=float).tolist()
    return {
        "data": [{"type": "scatter", "mode": "lines", "x": x, "y": frame[column].to_numpy(dtype=float).tolist(), "name": str(column)} for column in frame.columns],
        "layout": {"title": title, "xaxis": {"title": xlabel}, "yaxis": {"title": "Loading"}},
    }


def _surface_figure(frame: pd.DataFrame, title: str) -> Dict:
    return {
        "data": [
            {
                "type": "surface",
                "z": frame.to_numpy(dtype=float),
                "x": frame.columns.to_numpy(dtype=float).tolist(),
                "y": frame.index.to_numpy(dtype=float).tolist(),
                "colorscale": "Viridis",
            }
        ],
        "layout": {"title": title, "scene": {"xaxis": {"title": "Excitation (nm)"}, "yaxis": {"title": "Emission (nm)"}, "zaxis": {"title": "Intensity"}}},
    }


def _stern_volmer_figure(sv_res: Dict) -> Dict:
    x = np.asarray(sv_res["Concentration"], dtype=float)
    y = np.asarray(sv_res["Intensity"], dtype=float)
    predicted = np.asarray(sv_res["BestModel"]["Predicted"], dtype=float)
    order = np.argsort(x)
    return {
        "data": [
            {"type": "scatter", "mode": "markers", "x": x.tolist(), "y": y.tolist(), "name": "Observed"},
            {"type": "scatter", "mode": "lines", "x": x[order].tolist(), "y": predicted[order].tolist(), "name": str(sv_res["BestModel"]["Model"])},
        ],
        "layout": {"title": "Best Stern-Volmer fit", "xaxis": {"title": "Quencher concentration"}, "yaxis": {"title": "Fluorescence response"}},
    }
