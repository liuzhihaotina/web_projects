import os
import json
import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from flask import Flask, render_template, request

app = Flask(__name__)
DEFAULT_DATA_DIR = "data"

CELL_H_PX = 40

MIN_COL_W_PX = 40
MAX_COL_W_PX = 260
CHAR_PX = 8
COL_PAD_PX = 22

# x 轴子指标（底部斜排）参数
FOOTER_ROT_DEG = 35.0          # 使用 +35deg 或 -35deg 都可，CSS里统一用 -35deg
FOOTER_FONT_PX = 11
FOOTER_PAD_TOP = 2             # 文字距热力图（footer行顶部）尽量小
FOOTER_PAD_BOTTOM = 6          # 防裁切安全垫
FOOTER_MIN_H = 56
FOOTER_MAX_H = 130

YAXIS_WIDTH_DEFAULT = 170
CBAR_WIDTH = 88
MIN_LEGEND_PX = 220


def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float, np.integer, np.floating)) and not (
        isinstance(x, float) and np.isnan(x)
    )


def flatten_numeric_leaves(obj: Any, prefix: str = "") -> Dict[str, float]:
    out: Dict[str, float] = {}
    if _is_number(obj):
        out[prefix if prefix else "value"] = float(obj)
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(flatten_numeric_leaves(v, f"{prefix}.{k}" if prefix else str(k)))
        return out
    if isinstance(obj, list):
        for i, v in enumerate(obj):
            out.update(flatten_numeric_leaves(v, f"{prefix}[{i}]" if prefix else f"[{i}]"))
        return out
    return out


def parse_metric_json(path: str) -> Dict[str, float]:
    with open(path, "r", encoding="utf-8") as f:
        obj = json.load(f)

    if isinstance(obj, dict):
        for key in ["data", "values", "submetrics", "metrics", "result", "results"]:
            if key in obj and isinstance(obj[key], dict):
                candidate = {k: float(v) for k, v in obj[key].items() if _is_number(v)}
                if candidate:
                    return candidate

        top_candidate = {k: float(v) for k, v in obj.items() if _is_number(v)}
        if top_candidate:
            return top_candidate

    return flatten_numeric_leaves(obj)


def list_models(data_dir: str) -> List[str]:
    if not os.path.isdir(data_dir):
        return []
    models = [
        d for d in os.listdir(data_dir)
        if os.path.isdir(os.path.join(data_dir, d)) and not d.startswith(".")
    ]
    models.sort()
    return models


def list_metrics_for_model(model_dir: str) -> List[str]:
    if not os.path.isdir(model_dir):
        return []
    metrics = []
    for fn in os.listdir(model_dir):
        if fn.lower().endswith(".json") and not fn.startswith("."):
            metrics.append(os.path.splitext(fn)[0])
    metrics.sort()
    return metrics


def collect_all_metrics(data_dir: str, models: List[str]) -> List[str]:
    metric_set = set()
    for m in models:
        model_dir = os.path.join(data_dir, m)
        for metric in list_metrics_for_model(model_dir):
            metric_set.add(metric)
    return sorted(metric_set)


def models_with_metric_json(data_dir: str, models: List[str], metric: str) -> List[str]:
    out = []
    for model in models:
        p = os.path.join(data_dir, model, f"{metric}.json")
        if os.path.isfile(p):
            out.append(model)
    return out


def build_metric_dataframe(data_dir: str, models: List[str], metric: str) -> pd.DataFrame:
    valid_models = models_with_metric_json(data_dir, models, metric)
    if not valid_models:
        return pd.DataFrame()

    rows: Dict[str, Dict[str, float]] = {}
    all_submetrics = set()

    for model in valid_models:
        p = os.path.join(data_dir, model, f"{metric}.json")
        try:
            kv = parse_metric_json(p)
        except Exception:
            kv = {}
        rows[model] = kv
        all_submetrics.update(kv.keys())

    submetrics_sorted = sorted(all_submetrics)
    df = pd.DataFrame(index=valid_models, columns=submetrics_sorted, dtype=float)

    for model in valid_models:
        for sm in submetrics_sorted:
            df.loc[model, sm] = rows.get(model, {}).get(sm, np.nan)

    if df.notna().sum().sum() == 0:
        return pd.DataFrame()

    return df


def compute_range_1d(v: np.ndarray, robust: bool = True) -> Tuple[Optional[float], Optional[float]]:
    v = v[~np.isnan(v)]
    if v.size == 0:
        return None, None
    if robust and v.size >= 10:
        return float(np.quantile(v, 0.02)), float(np.quantile(v, 0.98))
    return float(np.min(v)), float(np.max(v))


def normalize_by_column(values: np.ndarray, robust: bool = True) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    if values.ndim != 2:
        raise ValueError("values must be 2D")

    n_rows, n_cols = values.shape
    col_min = np.full((n_cols,), np.nan, dtype=float)
    col_max = np.full((n_cols,), np.nan, dtype=float)

    for j in range(n_cols):
        mn, mx = compute_range_1d(values[:, j].astype(float), robust=robust)
        col_min[j] = np.nan if mn is None else float(mn)
        col_max[j] = np.nan if mx is None else float(mx)

    z_norm = np.full_like(values.astype(float), np.nan, dtype=float)
    for j in range(n_cols):
        mn, mx = col_min[j], col_max[j]
        if np.isnan(mn) or np.isnan(mx):
            continue
        denom = (mx - mn)
        col = values[:, j].astype(float)
        if abs(denom) < 1e-12:
            z_norm[:, j] = np.where(np.isnan(col), np.nan, 0.5)
        else:
            z_norm[:, j] = (col - mn) / denom

    return np.clip(z_norm, 0.0, 1.0), col_min, col_max


def fmt_cell(v: float, precision: int) -> str:
    if np.isnan(v):
        return ""
    if abs(v - int(v)) < 1e-12:
        return str(int(v))
    return f"{v:.{precision}f}".rstrip("0").rstrip(".")


def estimate_yaxis_width_px(labels: List[str]) -> int:
    if not labels:
        return YAXIS_WIDTH_DEFAULT
    max_chars = max(len(str(x)) for x in labels)
    w = 40 + int(max_chars * 9)
    return max(170, min(320, w))


def compute_col_widths(x_labels: List[str], text: Optional[List[List[str]]]) -> List[int]:
    n_cols = len(x_labels)
    if not text:
        out = []
        for j in range(n_cols):
            max_len = len(str(x_labels[j]))
            w = COL_PAD_PX + max_len * CHAR_PX
            out.append(int(max(MIN_COL_W_PX, min(MAX_COL_W_PX, w))))
        return out

    out = []
    for j in range(n_cols):
        max_len = len(str(x_labels[j]))
        for i in range(len(text)):
            s = text[i][j] if j < len(text[i]) else ""
            if s:
                max_len = max(max_len, len(str(s)))
        w = COL_PAD_PX + max_len * CHAR_PX
        out.append(int(max(MIN_COL_W_PX, min(MAX_COL_W_PX, w))))
    return out


def footer_height_px(x_labels: List[str]) -> int:
    """
    目标：
    - footer 尽量薄（贴近热力图）
    - 但必须保证斜着的最长标签不会被裁切
    近似：
      height ≈ sin(theta) * text_width + font_height + padding
    """
    if not x_labels:
        return FOOTER_MIN_H

    max_len = max(len(str(x)) for x in x_labels)
    text_w = max_len * CHAR_PX
    theta = math.radians(FOOTER_ROT_DEG)

    # 斜排后竖向投影 + 字体高度 + 上下安全垫
    h = int(math.sin(theta) * text_w + (FOOTER_FONT_PX * 1.6) + FOOTER_PAD_TOP + FOOTER_PAD_BOTTOM)
    return max(FOOTER_MIN_H, min(FOOTER_MAX_H, h))


@app.route("/", methods=["GET"])
def index():
    data_dir = request.args.get("data_dir", DEFAULT_DATA_DIR).strip() or DEFAULT_DATA_DIR

    models_all = list_models(data_dir)
    if not models_all:
        return render_template(
            "index.html",
            error=f"未找到模型文件夹：{data_dir}/modelX ... 请检查 data_dir 是否正确。",
            data_dir=data_dir,
            models_all=[],
            metrics_all=[],
            selected_models=[],
            selected_metrics=[],
            charts=[],
            settings={},
            constants={},
        )

    selected_models = request.args.getlist("models") or models_all
    selected_models = [m for m in selected_models if m in models_all] or models_all

    metrics_all = collect_all_metrics(data_dir, selected_models)
    if not metrics_all:
        return render_template(
            "index.html",
            error="未找到任何指标 JSON（*.json）。请检查每个模型文件夹下是否有 json。",
            data_dir=data_dir,
            models_all=models_all,
            metrics_all=[],
            selected_models=selected_models,
            selected_metrics=[],
            charts=[],
            settings={},
            constants={},
        )

    selected_metrics = request.args.getlist("metrics") or metrics_all
    selected_metrics = [mt for mt in selected_metrics if mt in metrics_all] or metrics_all

    show_text = request.args.get("show_text", "1") == "1"
    precision = int(request.args.get("precision", "4"))
    precision = max(0, min(8, precision))
    robust = request.args.get("robust", "1") == "1"

    charts = []
    global_footer_h = FOOTER_MIN_H  # ✅统一间距：所有图使用同一个 footer_h

    # 第一遍：算出每个图自己的 footer_h，并取最大作为全局 footer_h
    tmp = []
    for metric in selected_metrics:
        df = build_metric_dataframe(data_dir, selected_models, metric)
        if df.empty:
            tmp.append({"metric": metric, "empty": True})
            continue

        y_labels = df.index.tolist()
        x_labels = df.columns.tolist()

        fh = footer_height_px([str(x) for x in x_labels])
        global_footer_h = max(global_footer_h, fh)

        tmp.append(
            {
                "metric": metric,
                "empty": False,
                "df": df,          # 暂存
                "x_labels": x_labels,
                "y_labels": y_labels,
            }
        )

    # 第二遍：真正生成 charts，统一使用 global_footer_h（保证每个大指标间距一致）
    for item in tmp:
        if item.get("empty"):
            charts.append({"metric": item["metric"], "empty": True})
            continue

        metric = item["metric"]
        df = item["df"]
        y_labels = item["y_labels"]
        x_labels = item["x_labels"]

        raw = df.values.astype(float)
        z_norm, col_min, col_max = normalize_by_column(raw, robust=robust)

        text = None
        if show_text:
            text = [[fmt_cell(float(v), precision) for v in row] for row in raw]

        col_widths = compute_col_widths([str(x) for x in x_labels], text)
        min_matrix_width = int(sum(col_widths))

        n_rows = len(y_labels)
        footer_h = int(global_footer_h)  # ✅统一
        height = int(n_rows * CELL_H_PX + footer_h)

        legend_target = min(height, max(height, MIN_LEGEND_PX))
        yaxis_width = estimate_yaxis_width_px([str(x) for x in y_labels])

        customdata = []
        for i in range(raw.shape[0]):
            row_cd = []
            for j in range(raw.shape[1]):
                row_cd.append([
                    None if np.isnan(raw[i, j]) else float(raw[i, j]),
                    None if np.isnan(col_min[j]) else float(col_min[j]),
                    None if np.isnan(col_max[j]) else float(col_max[j]),
                ])
            customdata.append(row_cd)

        charts.append(
            {
                "metric": metric,
                "empty": False,
                "x": x_labels,
                "y": y_labels,
                "z": z_norm.tolist(),
                "text": text,
                "customdata": customdata,
                "col_widths": col_widths,
                "min_matrix_width": min_matrix_width,
                "height": height,
                "footer_h": footer_h,
                "yaxis_width": int(yaxis_width),
                "legend_target": int(legend_target),
            }
        )

    settings = dict(show_text=show_text, precision=precision, robust=robust)
    constants = dict(
        CELL_H_PX=CELL_H_PX,
        CBAR_WIDTH=CBAR_WIDTH,
        MIN_LEGEND_PX=MIN_LEGEND_PX,
    )

    return render_template(
        "index.html",
        error=None,
        data_dir=data_dir,
        models_all=models_all,
        metrics_all=metrics_all,
        selected_models=selected_models,
        selected_metrics=selected_metrics,
        charts=charts,
        settings=settings,
        constants=constants,
    )


if __name__ == "__main__":
    with app.test_request_context("/?data_dir=data"):
        index()
    app.run(host="0.0.0.0", port=5000)
