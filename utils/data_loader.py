import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _to_number(v: Any) -> Optional[float]:
    """尽量转成 float，失败返回 None"""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _infer_metric_name(json_path: Path, payload: Dict[str, Any]) -> str:
    """优先用 payload['metric']，否则用文件名"""
    if isinstance(payload.get("metric"), str) and payload["metric"].strip():
        return payload["metric"].strip()
    return json_path.stem


def _extract_submetrics(payload: Dict[str, Any]) -> Dict[str, Optional[float]]:
    """
    支持：
      1) {"metric":"accuracy","submetrics":{"top1":2.81,...}}
      2) {"metric":"accuracy","values":{...}} / {"data":{...}}
      3) {"top1":2.81,"top2":0.88,...}  (纯键值)
      4) {"submetrics":[{"name":"top1","value":2.81}, ...]}
    """
    for key in ("submetrics", "values", "data"):
        v = payload.get(key)
        if isinstance(v, dict):
            return {str(k): _to_number(val) for k, val in v.items()}

    sm_list = payload.get("submetrics")
    if isinstance(sm_list, list):
        out: Dict[str, Optional[float]] = {}
        for it in sm_list:
            if isinstance(it, dict) and "name" in it:
                out[str(it["name"])] = _to_number(it.get("value"))
        if out:
            return out

    # 兜底：把除了元字段外的 key 当子指标
    meta = {"metric", "name", "metric_name", "submetrics", "values", "data"}
    out = {}
    for k, v in payload.items():
        if k in meta:
            continue
        out[str(k)] = _to_number(v)
    return out


def load_from_data_dir(data_dir: Path) -> Tuple[List[str], Dict[str, Dict[str, Dict[str, Optional[float]]]]]:
    """
    目录：
      data/
        modelA/
          accuracy.json
          latency.json
        modelB/
          accuracy.json
          latency.json
    返回：
      models: [modelA, modelB, ...]
      metrics_map:
        metric -> model -> submetric -> value
    """
    if not data_dir.exists() or not data_dir.is_dir():
        return [], {}

    models = sorted([p.name for p in data_dir.iterdir() if p.is_dir() and not p.name.startswith(".")])

    metrics_map: Dict[str, Dict[str, Dict[str, Optional[float]]]] = {}

    for model in models:
        model_dir = data_dir / model
        for json_path in sorted(model_dir.glob("*.json")):
            try:
                payload = json.loads(json_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(payload, dict):
                continue

            metric = _infer_metric_name(json_path, payload)
            subm = _extract_submetrics(payload)

            metrics_map.setdefault(metric, {})
            metrics_map[metric].setdefault(model, {})

            for k, v in subm.items():
                metrics_map[metric][model][k] = v

    return models, metrics_map


def build_heatmaps(models: List[str], metrics_map: Dict[str, Dict[str, Dict[str, Optional[float]]]]):
    """
    输出列表，每个元素对应一个指标热力图：
      {
        "metric": str,
        "models": [...],
        "submetrics": [...],  # x 轴
        "z": [[...], ...]     # 行=模型，列=子指标
      }
    """
    heatmaps = []
    for metric in sorted(metrics_map.keys()):
        per_metric = metrics_map[metric]

        sub_set = set()
        for m in models:
            sub_set.update((per_metric.get(m) or {}).keys())
        submetrics = sorted(sub_set)

        z = []
        for m in models:
            row = []
            m_map = per_metric.get(m, {})
            for s in submetrics:
                row.append(m_map.get(s, None))
            z.append(row)

        heatmaps.append({
            "metric": metric,
            "models": models,
            "submetrics": submetrics,
            "z": z
        })
    return heatmaps
