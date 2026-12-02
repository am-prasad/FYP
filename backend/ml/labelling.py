import math
from typing import Any, Dict, List, Tuple
from backend.ml.config_loader import ConfigBundle


def assign_profile_label(
    z_scores: Dict[str, float],
    config_bundle: ConfigBundle
) -> Dict[str, Any]:
    """Assigns nearest-prototype profile label based on Euclidean distance in (IQ, EQ, SQ, AQ).
    Ties broken by lowest profile ID.
    Borderline if second_nearest - nearest < label_margin (0.25).
    """
    clip_val = config_bundle.clip
    label_margin = config_bundle.label_margin
    
    # Clip z-scores in order (IQ, EQ, SQ, AQ)
    z_vec = [
        max(-clip_val, min(clip_val, float(z_scores.get(q, 0.0))))
        for q in ("IQ", "EQ", "SQ", "AQ")
    ]
    
    distances: List[Tuple[float, int, str]] = []
    
    for profile in config_bundle.profiles:
        pid = profile["id"]
        p_name = profile["name"]
        proto = profile["prototype"]
        proto_vec = [
            float(proto.get(q, 0.0))
            for q in ("IQ", "EQ", "SQ", "AQ")
        ]
        
        # Euclidean distance
        dist = math.sqrt(sum((z - p) ** 2 for z, p in zip(z_vec, proto_vec)))
        distances.append((dist, pid, p_name))
        
    # Sort primarily by distance ascending, then by profile id ascending (tie-breaker)
    distances.sort(key=lambda x: (x[0], x[1]))
    
    nearest_dist, nearest_id, nearest_name = distances[0]
    second_dist, second_id, second_name = distances[1]
    gap = second_dist - nearest_dist
    borderline = bool(gap < label_margin)
    
    return {
        "id": nearest_id,
        "name": nearest_name,
        "distance": round(nearest_dist, 4),
        "distance_gap": round(gap, 4),
        "borderline": borderline,
        "runner_up_id": second_id,
        "runner_up_name": second_name,
        "all_distances": {pid: round(d, 4) for d, pid, _ in distances}
    }

