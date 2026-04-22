from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit, train_test_split

from core.features import FeatureExtractor
from core.models import AnalysisScope, EEMDataset, ExportConfig, ScriptFeatureSet


def extract_sample_id(filename: str, suffixes_to_remove: Optional[List[str]] = None) -> str:
    suffixes_to_remove = suffixes_to_remove or ["PEM"]
    stem = filename.rsplit(".", maxsplit=1)[0]
    stem_upper = stem.upper()
    for suffix in sorted(suffixes_to_remove, key=len, reverse=True):
        clean = suffix.strip()
        if not clean:
            continue
        if stem_upper.endswith(clean.upper()):
            stem = stem[: -len(clean)].rstrip("_- ")
            break
    return stem


def build_feature_table(
    datasets: Iterable[EEMDataset],
    scope: AnalysisScope,
    include_indices: bool = True,
    include_fri: bool = True,
    fri_regions: Optional[Dict] = None,
) -> pd.DataFrame:
    rows = []
    for dataset in datasets:
        row = {
            "SampleID": dataset.sample_id,
            "SourceFile": dataset.source_name,
            "InstrumentType": dataset.instrument_type,
            "FormatID": dataset.format_id,
            "Scope": scope.label,
        }
        try:
            frame = dataset.get_scope_frame(scope)
            if include_indices:
                row.update(FeatureExtractor.calculate_indices(frame))
                row.update(FeatureExtractor.calculate_peaks(frame))
            if include_fri:
                row.update(FeatureExtractor.calculate_fri(frame, regions=fri_regions))
        except Exception as exc:
            row["FeatureError"] = str(exc)
        rows.append(row)
    return pd.DataFrame(rows)


def build_unfolded_table(datasets: Iterable[EEMDataset], scope: AnalysisScope) -> pd.DataFrame:
    datasets = list(datasets)
    if not datasets:
        return pd.DataFrame()
    frames = [dataset.get_scope_frame(scope) for dataset in datasets]
    ref = frames[0]
    columns = [f"Ex{float(ex):g}_Em{float(em):g}" for em in ref.index for ex in ref.columns]
    records = []
    for dataset, frame in zip(datasets, frames):
        records.append([dataset.sample_id] + list(frame.to_numpy(dtype=float).reshape(-1)))
    return pd.DataFrame(records, columns=["SampleID"] + columns)


def build_tensor_payload(datasets: Iterable[EEMDataset], scope: AnalysisScope, labels_df: Optional[pd.DataFrame] = None) -> Dict:
    datasets = list(datasets)
    if not datasets:
        return {}
    frames = [dataset.get_scope_frame(scope) for dataset in datasets]
    masks = [dataset.get_scope_mask(scope) for dataset in datasets]
    tensor = np.stack([frame.to_numpy(dtype=float) for frame in frames], axis=0)
    mask = np.stack([frame.to_numpy(dtype=bool) for frame in masks], axis=0)
    sample_ids = [dataset.sample_id for dataset in datasets]
    payload = {
        "X": tensor,
        "mask": mask,
        "ex": frames[0].columns.to_numpy(dtype=float),
        "em": frames[0].index.to_numpy(dtype=float),
        "sample_ids": np.array(sample_ids, dtype=object),
    }
    if labels_df is not None and not labels_df.empty and "SampleID" in labels_df.columns:
        merged = pd.DataFrame({"SampleID": sample_ids}).merge(labels_df, on="SampleID", how="left")
        payload["labels"] = merged.drop(columns=["SampleID"]).to_numpy(dtype=object)
    else:
        payload["labels"] = np.empty((len(sample_ids), 0), dtype=object)
    return payload


def build_ml_export_archive(
    datasets: Iterable[EEMDataset],
    scope: AnalysisScope,
    export_config: ExportConfig,
    batch_results: Optional[pd.DataFrame],
    labels_df: Optional[pd.DataFrame],
    project_name: str,
    pca_result: Optional[Dict] = None,
    parafac_result: Optional[Dict] = None,
    script_feature_sets: Optional[Dict[str, ScriptFeatureSet]] = None,
    ml_options: Optional[Dict] = None,
) -> bytes:
    datasets = list(datasets)
    ml_options = ml_options or {}
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    root = f"exports/{project_name}/{timestamp}/{scope.value}"
    package_root = f"{root}/dataset"
    feature_sources = ml_options.get("feature_sources", {})
    selected_script_feature_sets = list(ml_options.get("script_feature_set_ids", []))
    include_batch = bool(feature_sources.get("batch", True))
    include_pca = bool(feature_sources.get("pca", False))
    include_parafac = bool(feature_sources.get("parafac", False))
    include_script = bool(feature_sources.get("script", False))
    split_strategy = ml_options.get("split_strategy", "random")
    split_ratios = ml_options.get("split_ratios", {"train": 0.7, "val": 0.15, "test": 0.15})
    random_seed = int(ml_options.get("random_seed", 42))
    split_label_column = ml_options.get("split_label_column")
    split_group_column = ml_options.get("split_group_column")
    conflict_policy = ml_options.get("column_conflict_policy", "prefix")
    package_type = str(ml_options.get("package_type", "hybrid"))
    include_training_templates = bool(ml_options.get("include_training_templates", True))
    package_profile = _resolve_package_profile(package_type)
    feature_table = _assemble_ml_feature_table(
        datasets,
        batch_results if include_batch else None,
        pca_result if include_pca else None,
        parafac_result if include_parafac else None,
        script_feature_sets or {},
        selected_script_feature_sets if include_script else [],
        conflict_policy=conflict_policy,
    )
    sample_ids = [dataset.sample_id for dataset in datasets]
    metadata_df = pd.DataFrame({"SampleID": sample_ids})
    if labels_df is not None and not labels_df.empty and "SampleID" in labels_df.columns:
        metadata_df = metadata_df.merge(labels_df, on="SampleID", how="left")
    split_payload = _build_split_payload(
        metadata_df,
        split_strategy=split_strategy,
        split_ratios=split_ratios,
        random_seed=random_seed,
        split_label_column=split_label_column,
        split_group_column=split_group_column,
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        _write_df_to_zip(archive, f"{package_root}/metadata/sample_table.csv", metadata_df, csv=True)
        _write_df_to_zip(archive, f"{package_root}/labels/labels.csv", metadata_df, csv=True)
        _write_json_to_zip(archive, f"{package_root}/splits/splits.json", split_payload["manifest"])
        for split_name, ids_frame in split_payload["frames"].items():
            _write_df_to_zip(archive, f"{package_root}/splits/{split_name}_ids.csv", ids_frame, csv=True)
        if export_config.include_features and package_profile["include_features"] and feature_table is not None:
            _write_df_to_zip(archive, f"{package_root}/features/features.csv", feature_table, csv=True)
            _write_json_to_zip(
                archive,
                f"{package_root}/features/feature_schema.json",
                {
                    "columns": list(feature_table.columns),
                    "selected_sources": {
                        "batch": include_batch,
                        "pca": include_pca,
                        "parafac": include_parafac,
                        "script_feature_sets": selected_script_feature_sets if include_script else [],
                    },
                },
            )
        if export_config.include_unfolded and package_profile["include_unfolded"]:
            unfolded = build_unfolded_table(datasets, scope)
            _write_df_to_zip(archive, f"{package_root}/spectral/unfolded.parquet", unfolded)
        if export_config.include_tensor and package_profile["include_tensor"]:
            tensor_payload = build_tensor_payload(datasets, scope, labels_df)
            tensor_bytes = io.BytesIO()
            np.savez(tensor_bytes, **tensor_payload)
            archive.writestr(f"{package_root}/tensor/tensor.npz", tensor_bytes.getvalue())
        if export_config.include_labels and package_profile["include_labels"]:
            labels = labels_df if labels_df is not None else pd.DataFrame({"SampleID": [dataset.sample_id for dataset in datasets]})
            _write_df_to_zip(archive, f"{package_root}/labels/target_labels.csv", labels, csv=True)
        if package_profile["include_images"]:
            _write_image_dataset(archive, package_root, datasets, scope, split_payload["lookup"])
        _write_text_to_zip(archive, f"{package_root}/dataset_card.md", _dataset_card_markdown(project_name, scope, metadata_df, feature_table, split_payload, selected_script_feature_sets))
        if include_training_templates:
            _write_starter_scripts(archive, package_root)

        manifest = {
            "scope": scope.label,
            "region": scope.region,
            "space": scope.space,
            "sample_count": len(datasets),
            "instrument_type": sorted({dataset.instrument_type for dataset in datasets}),
            "format_id": sorted({dataset.format_id for dataset in datasets}),
            "roi_bounds": {dataset.sample_id: dataset.roi_bounds for dataset in datasets if dataset.roi_bounds},
            "grid_audit": {dataset.sample_id: dataset.grid_audit.to_dict() if dataset.grid_audit else None for dataset in datasets},
            "generated_at": datetime.now().isoformat(),
            "column_map": {
                "features": list(feature_table.columns) if feature_table is not None else [],
                "labels": list(labels_df.columns) if labels_df is not None else ["SampleID"],
            },
            "task_type": ml_options.get("task_type", "classification"),
            "package_type": package_type,
            "package_profile": package_profile,
            "feature_sources": {
                "batch": include_batch,
                "pca": include_pca,
                "parafac": include_parafac,
                "script_feature_sets": selected_script_feature_sets if include_script else [],
            },
            "script_feature_sets": _script_feature_set_manifest(script_feature_sets or {}, selected_script_feature_sets if include_script else []),
            "include_training_templates": include_training_templates,
            "split_strategy": split_strategy,
            "split_ratios": split_ratios,
            "random_seed": random_seed,
            "split_label_column": split_label_column,
            "split_group_column": split_group_column,
            "splits": split_payload["manifest"],
        }
        archive.writestr(f"{package_root}/manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
    return buffer.getvalue()


def summarize_uploaded_text_file(filename: str, content: bytes) -> str:
    suffix = filename.lower().rsplit(".", maxsplit=1)[-1] if "." in filename else ""
    if suffix in {"txt", "csv", "json"}:
        text = content.decode("utf-8", errors="ignore")
        return text[:6000]
    if suffix == "xlsx":
        with io.BytesIO(content) as handle:
            df = pd.read_excel(handle)
        return df.head(20).to_csv(index=False)
    return f"Binary file attached: {filename}"


def _resolve_package_profile(package_type: str) -> Dict[str, bool]:
    profiles: Dict[str, Dict[str, bool]] = {
        "hybrid": {
            "include_features": True,
            "include_unfolded": True,
            "include_tensor": True,
            "include_labels": True,
            "include_images": True,
        },
        "classical_ml": {
            "include_features": True,
            "include_unfolded": False,
            "include_tensor": False,
            "include_labels": True,
            "include_images": False,
        },
        "spectral_table": {
            "include_features": True,
            "include_unfolded": True,
            "include_tensor": False,
            "include_labels": True,
            "include_images": False,
        },
        "deep_learning_tensor": {
            "include_features": False,
            "include_unfolded": False,
            "include_tensor": True,
            "include_labels": True,
            "include_images": False,
        },
        "image_dataset": {
            "include_features": False,
            "include_unfolded": False,
            "include_tensor": False,
            "include_labels": True,
            "include_images": True,
        },
    }
    return profiles.get(package_type, profiles["hybrid"]).copy()


def _write_df_to_zip(archive: zipfile.ZipFile, path: str, df: pd.DataFrame, csv: bool = False) -> None:
    if csv:
        archive.writestr(path, df.to_csv(index=False).encode("utf-8"))
        return
    buffer = io.BytesIO()
    df.to_parquet(buffer, index=False)
    archive.writestr(path, buffer.getvalue())


def _write_json_to_zip(archive: zipfile.ZipFile, path: str, payload: Dict) -> None:
    archive.writestr(path, json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"))


def _write_text_to_zip(archive: zipfile.ZipFile, path: str, text: str) -> None:
    archive.writestr(path, text.encode("utf-8"))


def _script_feature_set_manifest(script_feature_sets: Dict[str, ScriptFeatureSet], selected_ids: list[str]) -> list[Dict]:
    manifests = []
    for feature_set_id in selected_ids:
        feature_set = script_feature_sets.get(feature_set_id)
        if feature_set is None:
            continue
        manifests.append(
            {
                "feature_set_id": feature_set.feature_set_id,
                "name": feature_set.name,
                "updated_at": feature_set.updated_at,
                "scope_region": feature_set.scope_region,
                "dependency_status": feature_set.dependency_status,
                "sample_coverage": feature_set.sample_coverage,
                "column_schema": feature_set.column_schema,
            }
        )
    return manifests


def _assemble_ml_feature_table(
    datasets: list[EEMDataset],
    batch_results: Optional[pd.DataFrame],
    pca_result: Optional[Dict],
    parafac_result: Optional[Dict],
    script_feature_sets: Dict[str, ScriptFeatureSet],
    selected_script_feature_set_ids: list[str],
    *,
    conflict_policy: str = "prefix",
) -> pd.DataFrame:
    sample_ids = [dataset.sample_id for dataset in datasets]
    feature_table = pd.DataFrame({"SampleID": sample_ids})
    if batch_results is not None and not batch_results.empty:
        feature_table = feature_table.merge(batch_results, on="SampleID", how="left")
    if pca_result and isinstance(pca_result.get("scores"), pd.DataFrame):
        scores = pca_result["scores"].reset_index(names="SampleID")
        feature_table = feature_table.merge(scores, on="SampleID", how="left")
    if parafac_result and isinstance(parafac_result.get("A_scores"), pd.DataFrame):
        scores = parafac_result["A_scores"].reset_index(names="SampleID")
        feature_table = feature_table.merge(scores, on="SampleID", how="left")
    for feature_set_id in selected_script_feature_set_ids:
        feature_set = script_feature_sets.get(feature_set_id)
        if feature_set is None:
            continue
        table = feature_set.table.copy()
        if "SampleID" not in table.columns:
            raise ValueError(f"Script feature set '{feature_set.name}' does not include SampleID.")
        if table["SampleID"].astype(str).duplicated().any():
            raise ValueError(f"Script feature set '{feature_set.name}' contains duplicate SampleID rows.")
        renamed = {}
        for column in table.columns:
            if column == "SampleID":
                continue
            if column in feature_table.columns:
                if conflict_policy == "prefix":
                    renamed[column] = f"{feature_set.name}__{column}"
                else:
                    raise ValueError(f"Column conflict detected for script feature set '{feature_set.name}': {column}")
        if renamed:
            table = table.rename(columns=renamed)
        feature_table = feature_table.merge(table, on="SampleID", how="left")
    return feature_table


def _build_split_payload(
    metadata_df: pd.DataFrame,
    *,
    split_strategy: str,
    split_ratios: Dict[str, float],
    random_seed: int,
    split_label_column: Optional[str],
    split_group_column: Optional[str],
) -> Dict:
    sample_ids = metadata_df["SampleID"].astype(str).tolist()
    total = len(sample_ids)
    if total == 0:
        frames = {
            "train": pd.DataFrame({"SampleID": []}),
            "val": pd.DataFrame({"SampleID": []}),
            "test": pd.DataFrame({"SampleID": []}),
        }
        return {
            "lookup": {},
            "frames": frames,
            "manifest": {
                "strategy": split_strategy,
                "ratios": split_ratios,
                "counts": {key: 0 for key in frames},
                "random_seed": int(random_seed),
                "label_column": split_label_column,
                "group_column": split_group_column,
            },
        }

    train_ratio = float(split_ratios.get("train", 0.7))
    val_ratio = float(split_ratios.get("val", 0.15))
    test_ratio = float(split_ratios.get("test", 0.15))
    ratio_sum = train_ratio + val_ratio + test_ratio
    if not np.isclose(ratio_sum, 1.0):
        raise ValueError("Split ratios must sum to 1.0.")
    if min(train_ratio, val_ratio, test_ratio) < 0:
        raise ValueError("Split ratios must be non-negative.")

    if split_strategy == "random":
        train_ids, val_ids, test_ids = _random_split(sample_ids, train_ratio, val_ratio, random_seed)
    elif split_strategy == "stratified":
        train_ids, val_ids, test_ids = _stratified_split(
            metadata_df,
            train_ratio=train_ratio,
            val_ratio=val_ratio,
            random_seed=random_seed,
            split_label_column=split_label_column,
        )
    elif split_strategy == "grouped":
        train_ids, val_ids, test_ids = _grouped_split(
            metadata_df,
            train_ratio=train_ratio,
            val_ratio=val_ratio,
            random_seed=random_seed,
            split_group_column=split_group_column,
        )
    else:
        raise ValueError(f"Unsupported split strategy: {split_strategy}")

    lookup = {}
    for sample_id in train_ids:
        lookup[sample_id] = "train"
    for sample_id in val_ids:
        lookup[sample_id] = "val"
    for sample_id in test_ids:
        lookup[sample_id] = "test"
    frames = {
        "train": pd.DataFrame({"SampleID": train_ids}),
        "val": pd.DataFrame({"SampleID": val_ids}),
        "test": pd.DataFrame({"SampleID": test_ids}),
    }
    return {
        "lookup": lookup,
        "frames": frames,
        "manifest": {
            "strategy": split_strategy,
            "ratios": split_ratios,
            "counts": {key: int(len(frame)) for key, frame in frames.items()},
            "random_seed": int(random_seed),
            "label_column": split_label_column,
            "group_column": split_group_column,
        },
    }


def _random_split(sample_ids: list[str], train_ratio: float, val_ratio: float, random_seed: int) -> tuple[list[str], list[str], list[str]]:
    rng = np.random.default_rng(random_seed)
    shuffled = list(sample_ids)
    rng.shuffle(shuffled)
    total = len(shuffled)
    train_end = max(1, int(round(total * train_ratio))) if total else 0
    val_end = train_end + int(round(total * val_ratio))
    train_ids = shuffled[:train_end]
    val_ids = shuffled[train_end:val_end]
    test_ids = shuffled[val_end:]
    return train_ids, val_ids, test_ids


def _resolve_split_label_column(metadata_df: pd.DataFrame, split_label_column: Optional[str]) -> str:
    if split_label_column:
        if split_label_column not in metadata_df.columns:
            raise ValueError(f"Stratified split column not found: {split_label_column}")
        return str(split_label_column)
    candidates = [column for column in metadata_df.columns if column != "SampleID"]
    if len(candidates) == 1:
        return candidates[0]
    raise ValueError("Stratified split requires split_label_column when multiple label columns are present.")


def _resolve_split_group_column(metadata_df: pd.DataFrame, split_group_column: Optional[str]) -> str:
    if split_group_column:
        if split_group_column not in metadata_df.columns:
            raise ValueError(f"Grouped split column not found: {split_group_column}")
        return str(split_group_column)
    candidates = [column for column in metadata_df.columns if column != "SampleID"]
    if len(candidates) == 1:
        return candidates[0]
    raise ValueError("Grouped split requires split_group_column when multiple metadata columns are present.")


def _stratified_split(
    metadata_df: pd.DataFrame,
    *,
    train_ratio: float,
    val_ratio: float,
    random_seed: int,
    split_label_column: Optional[str],
) -> tuple[list[str], list[str], list[str]]:
    label_column = _resolve_split_label_column(metadata_df, split_label_column)
    working = metadata_df[["SampleID", label_column]].dropna()
    if len(working) != len(metadata_df):
        raise ValueError(f"Stratified split column '{label_column}' contains missing values.")
    class_counts = working[label_column].value_counts()
    if (class_counts < 2).any():
        raise ValueError(f"Stratified split requires at least 2 samples per class in '{label_column}'.")
    sample_ids = working["SampleID"].astype(str).to_numpy()
    labels = working[label_column].astype(str).to_numpy()
    remaining_ratio = 1.0 - train_ratio
    train_ids, temp_ids, _train_labels, temp_labels = train_test_split(
        sample_ids,
        labels,
        test_size=remaining_ratio,
        random_state=random_seed,
        stratify=labels,
    )
    if len(temp_ids) == 0:
        return list(train_ids), [], []
    temp_val_ratio = val_ratio / remaining_ratio if remaining_ratio > 0 else 0.0
    temp_label_counts = pd.Series(temp_labels).value_counts()
    if len(temp_ids) < 2 or temp_val_ratio <= 0 or temp_val_ratio >= 1 or (temp_label_counts < 2).any():
        val_ids = temp_ids[: int(round(len(temp_ids) * temp_val_ratio))]
        test_ids = temp_ids[len(val_ids):]
        return list(train_ids), list(val_ids), list(test_ids)
    val_ids, test_ids = train_test_split(
        temp_ids,
        test_size=1.0 - temp_val_ratio,
        random_state=random_seed,
        stratify=temp_labels,
    )
    return list(train_ids), list(val_ids), list(test_ids)


def _grouped_split(
    metadata_df: pd.DataFrame,
    *,
    train_ratio: float,
    val_ratio: float,
    random_seed: int,
    split_group_column: Optional[str],
) -> tuple[list[str], list[str], list[str]]:
    group_column = _resolve_split_group_column(metadata_df, split_group_column)
    working = metadata_df[["SampleID", group_column]].dropna()
    if len(working) != len(metadata_df):
        raise ValueError(f"Grouped split column '{group_column}' contains missing values.")
    groups = working[group_column].astype(str).to_numpy()
    sample_ids = working["SampleID"].astype(str).to_numpy()
    unique_groups = np.unique(groups)
    if len(unique_groups) < 3:
        raise ValueError("Grouped split requires at least 3 distinct groups.")
    first = GroupShuffleSplit(n_splits=1, train_size=train_ratio, random_state=random_seed)
    train_index, temp_index = next(first.split(sample_ids, groups=groups))
    train_ids = sample_ids[train_index]
    temp_ids = sample_ids[temp_index]
    temp_groups = groups[temp_index]
    remaining_ratio = 1.0 - train_ratio
    temp_val_ratio = val_ratio / remaining_ratio if remaining_ratio > 0 else 0.0
    if len(np.unique(temp_groups)) < 2 or temp_val_ratio <= 0 or temp_val_ratio >= 1:
        val_cut = int(round(len(temp_ids) * temp_val_ratio))
        return list(train_ids), list(temp_ids[:val_cut]), list(temp_ids[val_cut:])
    second = GroupShuffleSplit(n_splits=1, train_size=temp_val_ratio, random_state=random_seed)
    val_index, test_index = next(second.split(temp_ids, groups=temp_groups))
    return list(train_ids), list(temp_ids[val_index]), list(temp_ids[test_index])


def _write_image_dataset(archive: zipfile.ZipFile, package_root: str, datasets: list[EEMDataset], scope: AnalysisScope, split_lookup: Dict[str, str]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    image_manifest = []
    for dataset in datasets:
        frame = dataset.get_scope_frame(scope)
        normalized = frame.to_numpy(dtype=float)
        finite = np.isfinite(normalized)
        if finite.any():
            min_value = np.nanmin(normalized[finite])
            max_value = np.nanmax(normalized[finite])
            if max_value > min_value:
                normalized = (normalized - min_value) / (max_value - min_value)
            else:
                normalized = np.zeros_like(normalized)
        normalized = np.nan_to_num(normalized, nan=0.0, posinf=1.0, neginf=0.0)
        image_bytes = io.BytesIO()
        image_array = np.clip(normalized * 255.0, 0, 255).astype(np.uint8)
        figure = plt.figure(figsize=(4, 4), dpi=120)
        try:
            axis = figure.add_subplot(111)
            axis.imshow(image_array, aspect="auto", cmap="viridis")
            axis.set_title(dataset.sample_id)
            axis.set_xlabel("Excitation")
            axis.set_ylabel("Emission")
            figure.tight_layout()
            figure.savefig(image_bytes, format="png", bbox_inches="tight")
        finally:
            plt.close(figure)
        split = split_lookup.get(dataset.sample_id, "full")
        image_path = f"{package_root}/images/{split}/{dataset.sample_id}.png"
        archive.writestr(image_path, image_bytes.getvalue())
        npy_bytes = io.BytesIO()
        np.save(npy_bytes, frame.to_numpy(dtype=np.float32))
        archive.writestr(f"{package_root}/images/{split}/{dataset.sample_id}.npy", npy_bytes.getvalue())
        image_manifest.append({"SampleID": dataset.sample_id, "split": split, "image_path": image_path})
    _write_df_to_zip(archive, f"{package_root}/images/images_manifest.csv", pd.DataFrame(image_manifest), csv=True)


def _dataset_card_markdown(project_name: str, scope: AnalysisScope, metadata_df: pd.DataFrame, feature_table: pd.DataFrame, split_payload: Dict, selected_script_feature_set_ids: list[str]) -> str:
    return (
        f"# {project_name} ML Dataset\n\n"
        f"- Scope: {scope.label}\n"
        f"- Samples: {len(metadata_df)}\n"
        f"- Feature columns: {len(feature_table.columns) if feature_table is not None else 0}\n"
        f"- Split strategy: {split_payload['manifest']['strategy']}\n"
        f"- Random seed: {split_payload['manifest'].get('random_seed')}\n"
        f"- Stratify column: {split_payload['manifest'].get('label_column') or 'None'}\n"
        f"- Group column: {split_payload['manifest'].get('group_column') or 'None'}\n"
        f"- Input contract: imported EEM matrices are assumed to be preprocessed upstream before SmartEEM analysis\n"
        f"- Script feature sets: {', '.join(selected_script_feature_set_ids) if selected_script_feature_set_ids else 'None'}\n"
    )


def _write_starter_scripts(archive: zipfile.ZipFile, package_root: str) -> None:
    examples_root = Path(__file__).resolve().parent.parent / "examples"
    for filename in [
        "read_sklearn_export.py",
        "read_pytorch_export.py",
        "train_sklearn_baseline.py",
        "train_pytorch_baseline.py",
    ]:
        path = examples_root / filename
        if path.exists():
            archive.writestr(f"{package_root}/scripts/{filename}", path.read_text(encoding="utf-8"))
