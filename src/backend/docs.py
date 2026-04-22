from __future__ import annotations


SCRIPT_REFERENCE = {
    "signature": "def run(dataset, frame, scope, context=None):",
    "returns": {
        "single_row": "Return one dict for one sample.",
        "multi_row": "Return a list of dict rows.",
        "text_summary": "Return {'summary': '...'} for text-only output.",
    },
    "context_keys": {
        "scope_region": "Current user-facing scope region: full or roi.",
        "data_space": "Resolved backend data space: raw or aligned.",
        "aux_files": "User uploaded auxiliary files parsed into dataframe/text payloads.",
        "batch_results": "Cached batch feature tables keyed by scope region.",
        "metadata": "Workspace metadata and parser messages.",
    },
    "examples": [
        {
            "title": "Single-sample mean intensity",
            "description": "Compute a simple custom statistic from the current sample frame.",
            "code": (
                "def run(dataset, frame, scope, context=None):\n"
                "    return {\n"
                "        'SampleID': dataset.sample_id,\n"
                "        'Scope': scope,\n"
                "        'MeanIntensity': float(frame.to_numpy().mean()),\n"
                "    }\n"
            ),
        },
        {
            "title": "Peak window maximum",
            "description": "Measure the strongest signal in a custom Ex/Em window.",
            "code": (
                "def run(dataset, frame, scope, context=None):\n"
                "    window = frame.loc[(frame.index >= 320) & (frame.index <= 420),\n"
                "                       (frame.columns >= 250) & (frame.columns <= 320)]\n"
                "    return {\n"
                "        'SampleID': dataset.sample_id,\n"
                "        'WindowMax': float(window.max().max()),\n"
                "    }\n"
            ),
        },
        {
            "title": "Dataset-level summary",
            "description": "Emit one summary row after scanning every sample.",
            "code": (
                "def run(dataset, frame, scope, context=None):\n"
                "    values = context.setdefault('collector', [])\n"
                "    values.append(float(frame.to_numpy().mean()))\n"
                "    if dataset.sample_id != context['metadata']['sample_ids'][-1]:\n"
                "        return None\n"
                "    return {\n"
                "        'Scope': scope,\n"
                "        'DatasetMeanOfMeans': float(sum(values) / len(values)),\n"
                "    }\n"
            ),
        },
        {
            "title": "Join with aux file metadata",
            "description": "Read an uploaded CSV/XLSX aux file and match rows by SampleID.",
            "code": (
                "def run(dataset, frame, scope, context=None):\n"
                "    aux = context['aux_files']['metadata_table']\n"
                "    meta_df = aux['dataframe']\n"
                "    row = meta_df.loc[meta_df['SampleID'] == dataset.sample_id].iloc[0]\n"
                "    return {\n"
                "        'SampleID': dataset.sample_id,\n"
                "        'LandUse': row['LandUse'],\n"
                "        'MeanIntensity': float(frame.to_numpy().mean()),\n"
                "    }\n"
            ),
        },
        {
            "title": "Use aux file text settings",
            "description": "Read a small text/JSON aux file to drive a custom threshold.",
            "code": (
                "import json\n\n"
                "def run(dataset, frame, scope, context=None):\n"
                "    settings = json.loads(context['aux_files']['settings']['text'])\n"
                "    threshold = float(settings.get('threshold', 0.5))\n"
                "    frac = float((frame.to_numpy() > threshold).mean())\n"
                "    return {\n"
                "        'SampleID': dataset.sample_id,\n"
                "        'AboveThresholdFraction': frac,\n"
                "    }\n"
            ),
        },
        {
            "title": "Return summary plus rows",
            "description": "Return multiple rows and a short summary string for the UI.",
            "code": (
                "def run(dataset, frame, scope, context=None):\n"
                "    row = {\n"
                "        'SampleID': dataset.sample_id,\n"
                "        'MaxIntensity': float(frame.max().max()),\n"
                "    }\n"
                "    summaries = context.setdefault('summaries', [])\n"
                "    summaries.append(row['MaxIntensity'])\n"
                "    if dataset.sample_id == context['metadata']['sample_ids'][-1]:\n"
                "        return [row, {'summary': f\"Average max intensity = {sum(summaries)/len(summaries):.4f}\"}]\n"
                "    return row\n"
            ),
        },
    ],
}


HELP_CONTENT = {
    "overview": [
        "Current parser support: Standard CSV (any instrument), Horiba Aqualog .dat.",
        "SmartEEM assumes imported EEM matrices have already been preprocessed upstream (for example blank subtraction, Raman normalization, inner-filter correction, and scatter handling).",
        "User-facing analysis regions are Full and ROI.",
        "Alignment is hidden unless grid inconsistency is detected.",
        "All analysis pages keep results directly below the parameter area.",
    ],
    "about": {
        "name": "SmartEEM",
        "edition": "Vue + FastAPI Edition",
        "focus": "EEM post-processing, chemometrics, AI-assisted interpretation, and ML-ready exports.",
        "citation_note": "Use exported manifest and report files to document scope, alignment, and software version in manuscripts.",
    },
}
