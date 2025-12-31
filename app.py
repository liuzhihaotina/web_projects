import os
import json
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from flask import Flask, render_template, request

app = Flask(__name__)
DEFAULT_DATA_DIR = "data"

CELL_H_PX = 40
MIN_CELL_W_PX = 40

TOP_MARGIN = 10
BOTTOM_MARGIN = 80

MATRIX_LEFT_MARGIN = 0
MATRIX_RIGHT_MARGIN = 0

# 默认宽度（最终每个图会按标签长度自适应）
YAXIS_WIDTH_DEFAULT = 170
CBAR_WIDTH = 88

COLOR_SCALE = "Turbo"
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


def compute_range(values: np.ndarray, robust: bool = True) -> Tuple[Optional[float], Optional[float]]:
    v = values[~np.isnan(values)]
    if v.size == 0:
        return None, None
    if robust and v.size >= 10:
        return float(np.quantile(v, 0.02)), float(np.quantile(v, 0.98))
    return float(np.min(v)), float(np.max(v))


def fmt_cell(v: float, precision: int) -> str:
    if np.isnan(v):
        return ""
    if abs(v - int(v)) < 1e-12:
        return str(int(v))
    return f"{v:.{precision}f}".rstrip("0").rstrip(".")


def plot_total_height_px(n_rows: int) -> int:
    return n_rows * CELL_H_PX + TOP_MARGIN + BOTTOM_MARGIN


def fixed_font_size() -> int:
    if MIN_CELL_W_PX >= 48:
        return 13
    if MIN_CELL_W_PX >= 40:
        return 12
    if MIN_CELL_W_PX >= 34:
        return 11
    return 10


def legend_style_for_len_px(legend_len_px: int) -> Dict[str, int]:
    nticks = max(3, min(7, int(round(legend_len_px / 110.0)) + 1))  # 3~7
    tickfont = 10 if legend_len_px < 240 else (11 if legend_len_px < 420 else 12)
    thickness = 14 if legend_len_px < 260 else (16 if legend_len_px < 460 else 18)
    return {"nticks": nticks, "tickfont": tickfont, "thickness": thickness}


def estimate_yaxis_width_px(labels: List[str]) -> int:
    """
    ✅ 解决“只显示末尾字母”的核心：Y轴面板太窄导致标签被clip。
    这里根据最长标签长度估算需要的像素宽度，并限制上下界避免喧宾夺主。
    """
    if not labels:
        return YAXIS_WIDTH_DEFAULT
    max_chars = max(len(str(x)) for x in labels)
    # 经验：每个字符约 8~9px + 左右留白
    w = 40 + int(max_chars * 9)
    return max(170, min(320, w))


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
    unify = request.args.get("unify", "0") == "1"
    robust = request.args.get("robust", "1") == "1"

    global_zmin, global_zmax = None, None
    if unify and selected_metrics:
        all_vals = []
        for metric in selected_metrics:
            df = build_metric_dataframe(data_dir, selected_models, metric)
            if not df.empty:
                all_vals.append(df.values.astype(float).ravel())
        if all_vals:
            flat = np.concatenate(all_vals)
            global_zmin, global_zmax = compute_range(flat, robust=robust)

    charts = []
    font_size = fixed_font_size()

    for metric in selected_metrics:
        df = build_metric_dataframe(data_dir, selected_models, metric)
        if df.empty:
            charts.append({"metric": metric, "empty": True})
            continue

        zmin, zmax = (global_zmin, global_zmax) if unify else compute_range(
            df.values.astype(float), robust=robust
        )

        n_rows = len(df.index)
        n_cols = len(df.columns)
        min_matrix_width = n_cols * MIN_CELL_W_PX + MATRIX_LEFT_MARGIN + MATRIX_RIGHT_MARGIN

        total_h = plot_total_height_px(n_rows)
        grid_h = n_rows * CELL_H_PX

        # 色条最小高度策略（不超过整张图）
        legend_len_px = min(total_h, max(grid_h, MIN_LEGEND_PX))
        legend_len = legend_len_px / total_h if total_h > 0 else 1.0

        grid_center_px = BOTTOM_MARGIN + grid_h / 2.0
        legend_y = grid_center_px / total_h if total_h > 0 else 0.5
        legend_y = max(0.05, min(0.95, legend_y))
        legend_len = max(0.15, min(1.0, legend_len))

        lg = legend_style_for_len_px(int(legend_len_px))

        # ✅ 新增：Y轴面板宽度按模型名自适应
        y_labels = df.index.tolist()
        yaxis_width = estimate_yaxis_width_px([str(x) for x in y_labels])

        text = None
        if show_text:
            text = [[fmt_cell(float(v), precision) for v in row] for row in df.values.astype(float)]

        charts.append(
            {
                "metric": metric,
                "empty": False,
                "x": df.columns.tolist(),
                "y": y_labels,
                "z": df.values.astype(float).tolist(),
                "text": text,
                "zmin": zmin,
                "zmax": zmax,
                "height": int(total_h),
                "legend_len": float(legend_len),
                "legend_y": float(legend_y),
                "legend_nticks": int(lg["nticks"]),
                "legend_tickfont": int(lg["tickfont"]),
                "legend_thickness": int(lg["thickness"]),
                "font_size": font_size,
                "n_rows": n_rows,
                "n_cols": n_cols,
                "min_matrix_width": max(1, int(min_matrix_width)),
                "yaxis_width": int(yaxis_width),
            }
        )

    settings = dict(show_text=show_text, precision=precision, unify=unify, robust=robust)
    constants = dict(
        CELL_H_PX=CELL_H_PX,
        MIN_CELL_W_PX=MIN_CELL_W_PX,
        TOP_MARGIN=TOP_MARGIN,
        BOTTOM_MARGIN=BOTTOM_MARGIN,
        YAXIS_WIDTH_DEFAULT=YAXIS_WIDTH_DEFAULT,
        CBAR_WIDTH=CBAR_WIDTH,
        MATRIX_LEFT_MARGIN=MATRIX_LEFT_MARGIN,
        MATRIX_RIGHT_MARGIN=MATRIX_RIGHT_MARGIN,
        COLOR_SCALE=COLOR_SCALE,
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
