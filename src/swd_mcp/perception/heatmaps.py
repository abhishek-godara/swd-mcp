"""Pure NumPy/Pillow + trimesh physics/DfAM heatmap analyzer and software renderer."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from PIL import Image
from scipy.spatial import cKDTree

from swd_mcp.perception.annotator import build_labeled_contact_sheet

# Heatmap RGB palette (uint8)
_COLOR_SAFE_GREEN = (46, 204, 113)
_COLOR_CAUTION_YELLOW = (241, 196, 15)
_COLOR_WARNING_ORANGE = (243, 156, 18)
_COLOR_ERROR_RED = (231, 76, 60)
_COLOR_TIGHT_PURPLE = (155, 89, 182)
_COLOR_UNKNOWN_SLATE = (148, 163, 184)
_VIEW_BG = (20, 24, 32)

# Orthonormal camera basis: (forward_from_target_to_camera, hint_up)
_CAMERA_DIRS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {
    "iso": ((1.0, -1.0, 0.8), (0.0, 0.0, 1.0)),
    "isometric": ((1.0, -1.0, 0.8), (0.0, 0.0, 1.0)),
    "iso_back": ((-1.0, 1.0, 0.8), (0.0, 0.0, 1.0)),
    "front": ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "back": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "right": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "left": ((-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "top": ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
    "bottom": ((0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
}


def _load_mesh(mesh_or_path: trimesh.Trimesh | trimesh.Scene | str | Path) -> trimesh.Trimesh:
    if isinstance(mesh_or_path, trimesh.Trimesh):
        mesh = mesh_or_path.copy()
    elif isinstance(mesh_or_path, trimesh.Scene):
        mesh = mesh_or_path.to_geometry()
    else:
        path = Path(mesh_or_path)
        if not path.exists():
            raise FileNotFoundError(f"Mesh file not found: {path}")
        loaded = trimesh.load(str(path), force="mesh", process=True)
        if isinstance(loaded, trimesh.Scene):
            mesh = loaded.to_geometry()
        elif isinstance(loaded, trimesh.Trimesh):
            mesh = loaded
        else:
            raise TypeError(f"Unsupported mesh type loaded from {path}: {type(loaded).__name__}")

    if len(mesh.vertices) == 0 or len(mesh.faces) == 0:
        raise ValueError("Mesh contains no vertices or faces.")
    return mesh


def _unit_vector(vec: Sequence[float]) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float64).reshape(3)
    norm = float(np.linalg.norm(arr))
    if norm < 1e-12:
        raise ValueError(f"Direction vector must be non-zero, got {vec}.")
    return arr / norm


def _bbox_diag(mesh: trimesh.Trimesh) -> float:
    return float(np.linalg.norm(mesh.bounds[1] - mesh.bounds[0]))


def _sample_surface_interior(
    mesh: trimesh.Trimesh,
    max_samples: int,
    *,
    seed: int = 42,
    edge_margin: float = 0.12,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Deterministically sample points strictly inside triangles weighted by surface area."""
    if max_samples < 1:
        raise ValueError(f"max_samples must be >= 1, got {max_samples}.")

    rng = np.random.default_rng(seed)
    areas = np.asarray(mesh.area_faces, dtype=np.float64)
    total_area = float(areas.sum())
    n_faces = len(mesh.faces)

    if total_area <= 0.0:
        face_idx = np.arange(min(n_faces, max_samples), dtype=np.int64)
    else:
        probs = areas / total_area
        if n_faces <= max_samples:
            # Ensure every non-degenerate face is sampled at least once
            remaining = max_samples - n_faces
            base_idx = np.arange(n_faces, dtype=np.int64)
            extra = rng.choice(n_faces, size=remaining, replace=True, p=probs) if remaining > 0 else np.empty(0, dtype=np.int64)
            face_idx = np.concatenate([base_idx, extra])
        else:
            face_idx = rng.choice(n_faces, size=max_samples, replace=True, p=probs)

    tris = mesh.triangles[face_idx]  # (S, 3, 3)
    # Random barycentric weights pulled slightly away from triangle edges to avoid glancing corner hits
    r1 = np.sqrt(rng.random(len(face_idx)))
    r2 = rng.random(len(face_idx))
    u = 1.0 - r1
    v = r1 * (1.0 - r2)
    w = r1 * r2
    bary = np.stack([u, v, w], axis=1)
    # Pull toward centroid (1/3, 1/3, 1/3) by edge_margin
    if edge_margin > 0.0:
        bary = bary * (1.0 - edge_margin) + (edge_margin / 3.0)

    pts = np.einsum("ij,ijk->ik", bary, tris)
    normals = np.asarray(mesh.face_normals[face_idx], dtype=np.float64)
    return pts, normals, face_idx


def _ray_triangle_first_hit(
    origins: np.ndarray,
    directions: np.ndarray,
    source_faces: np.ndarray | None,
    mesh: trimesh.Trimesh,
    *,
    eps: float,
    prefer_exit_normals: bool = True,
) -> tuple[np.ndarray, np.ndarray, str]:
    """Find first positive hit distance per ray using Embree if available, else batched Möller-Trumbore."""
    n_rays = len(origins)
    hit_dist = np.full(n_rays, np.inf, dtype=np.float64)
    hit_face = np.full(n_rays, -1, dtype=np.int64)

    if getattr(trimesh.ray, "has_embree", False):
        locs, idx_ray, idx_tri = mesh.ray.intersects_location(
            ray_origins=origins,
            ray_directions=directions,
            multiple_hits=True,
        )
        if len(idx_ray) > 0:
            face_normals = np.asarray(mesh.face_normals, dtype=np.float64)
            dists = np.linalg.norm(locs - origins[idx_ray], axis=1)
            ndot = np.einsum("ij,ij->i", face_normals[idx_tri], directions[idx_ray])
            valid = dists > eps
            if source_faces is not None:
                valid &= idx_tri != source_faces[idx_ray]

            pref_dist = np.full(n_rays, np.inf, dtype=np.float64)
            pref_face = np.full(n_rays, -1, dtype=np.int64)
            for k in np.nonzero(valid)[0]:
                r = int(idx_ray[k])
                d = float(dists[k])
                t = int(idx_tri[k])
                if d < hit_dist[r]:
                    hit_dist[r] = d
                    hit_face[r] = t
                if prefer_exit_normals and ndot[k] > 0.0 and d < pref_dist[r]:
                    pref_dist[r] = d
                    pref_face[r] = t
            if prefer_exit_normals:
                use_pref = np.isfinite(pref_dist)
                hit_dist[use_pref] = pref_dist[use_pref]
                hit_face[use_pref] = pref_face[use_pref]
        return hit_dist, hit_face, "embree"

    # Pure-NumPy batched Möller-Trumbore (works with zero rtree/embree)
    tris = np.asarray(mesh.triangles, dtype=np.float64)
    face_normals = np.asarray(mesh.face_normals, dtype=np.float64)
    v0 = tris[:, 0, :]
    e1 = tris[:, 1, :] - v0
    e2 = tris[:, 2, :] - v0
    n_tris = len(tris)

    pref_dist = np.full(n_rays, np.inf, dtype=np.float64)
    pref_face = np.full(n_rays, -1, dtype=np.int64)

    ray_batch = 64
    tri_batch = 2048
    det_eps = 1e-12
    bary_tol = 1e-7

    for r0 in range(0, n_rays, ray_batch):
        r1 = min(r0 + ray_batch, n_rays)
        o_b = origins[r0:r1]          # (R, 3)
        d_b = directions[r0:r1]       # (R, 3)
        sf_b = source_faces[r0:r1] if source_faces is not None else None
        r_len = r1 - r0

        best_d = np.full(r_len, np.inf, dtype=np.float64)
        best_f = np.full(r_len, -1, dtype=np.int64)
        best_pd = np.full(r_len, np.inf, dtype=np.float64)
        best_pf = np.full(r_len, -1, dtype=np.int64)

        for t0 in range(0, n_tris, tri_batch):
            t1 = min(t0 + tri_batch, n_tris)
            v0_b = v0[t0:t1]
            e1_b = e1[t0:t1]
            e2_b = e2[t0:t1]
            fn_b = face_normals[t0:t1]

            # h = d x e2 -> (R, T, 3)
            h = np.cross(d_b[:, None, :], e2_b[None, :, :])
            det = np.einsum("rtk,tk->rt", h, e1_b)
            valid = np.abs(det) > det_eps
            inv_det = np.zeros_like(det)
            inv_det[valid] = 1.0 / det[valid]

            s = o_b[:, None, :] - v0_b[None, :, :]
            u = inv_det * np.einsum("rtk,rtk->rt", s, h)
            valid &= (u >= -bary_tol) & (u <= 1.0 + bary_tol)

            q = np.cross(s, e1_b[None, :, :])
            v = inv_det * np.einsum("rk,rtk->rt", d_b, q)
            valid &= (v >= -bary_tol) & (u + v <= 1.0 + bary_tol)

            t = inv_det * np.einsum("tk,rtk->rt", e2_b, q)
            valid &= t > eps

            if sf_b is not None:
                tri_ids = np.arange(t0, t1, dtype=np.int64)
                valid &= tri_ids[None, :] != sf_b[:, None]

            if not np.any(valid):
                continue

            t_masked = np.where(valid, t, np.inf)
            local_min_idx = np.argmin(t_masked, axis=1)
            local_min_val = t_masked[np.arange(r_len), local_min_idx]
            improved = local_min_val < best_d
            if np.any(improved):
                rows = np.nonzero(improved)[0]
                best_d[rows] = local_min_val[rows]
                best_f[rows] = t0 + local_min_idx[rows]

            if prefer_exit_normals:
                ndot = np.einsum("rk,tk->rt", d_b, fn_b)
                p_valid = valid & (ndot > 0.0)
                if np.any(p_valid):
                    pt_masked = np.where(p_valid, t, np.inf)
                    p_idx = np.argmin(pt_masked, axis=1)
                    p_val = pt_masked[np.arange(r_len), p_idx]
                    p_imp = p_val < best_pd
                    if np.any(p_imp):
                        rows = np.nonzero(p_imp)[0]
                        best_pd[rows] = p_val[rows]
                        best_pf[rows] = t0 + p_idx[rows]

        hit_dist[r0:r1] = best_d
        hit_face[r0:r1] = best_f
        pref_dist[r0:r1] = best_pd
        pref_face[r0:r1] = best_pf

    if prefer_exit_normals:
        use_pref = np.isfinite(pref_dist)
        hit_dist[use_pref] = pref_dist[use_pref]
        hit_face[use_pref] = pref_face[use_pref]

    return hit_dist, hit_face, "moller_trumbore_numpy"


def _points_inside_mesh(points: np.ndarray, mesh: trimesh.Trimesh) -> np.ndarray:
    """Exact odd-even ray parity containment check in pure NumPy (no rtree required)."""
    n_pts = len(points)
    if n_pts == 0:
        return np.zeros(0, dtype=bool)

    # Quick AABB filter first
    bmin, bmax = mesh.bounds
    eps = max(1e-6, _bbox_diag(mesh) * 1e-6)
    in_box = np.all((points >= bmin - eps) & (points <= bmax + eps), axis=1)
    inside = np.zeros(n_pts, dtype=bool)
    cand_indices = np.nonzero(in_box)[0]
    if len(cand_indices) == 0:
        return inside

    # Non-axis-aligned direction avoids coplanar edge grazing with rectilinear boxes
    ray_dir = _unit_vector((0.8312, 0.4173, 0.3674))
    tris = np.asarray(mesh.triangles, dtype=np.float64)
    v0 = tris[:, 0, :]
    e1 = tris[:, 1, :] - v0
    e2 = tris[:, 2, :] - v0
    h = np.cross(ray_dir[None, :], e2)
    det = np.einsum("tk,tk->t", e1, h)
    valid_tri = np.abs(det) > 1e-12
    v0_v = v0[valid_tri]
    e1_v = e1[valid_tri]
    e2_v = e2[valid_tri]
    h_v = h[valid_tri]
    inv_det_v = 1.0 / det[valid_tri]

    pts_c = points[cand_indices]
    hit_counts = np.zeros(len(cand_indices), dtype=np.int64)
    tri_batch = 2048
    pt_batch = 128

    for p0 in range(0, len(cand_indices), pt_batch):
        p1 = min(p0 + pt_batch, len(cand_indices))
        o_b = pts_c[p0:p1]
        counts = np.zeros(p1 - p0, dtype=np.int64)
        for t0 in range(0, len(v0_v), tri_batch):
            t1 = min(t0 + tri_batch, len(v0_v))
            s = o_b[:, None, :] - v0_v[None, t0:t1, :]
            u = np.einsum("ptk,tk->pt", s, h_v[t0:t1]) * inv_det_v[None, t0:t1]
            q = np.cross(s, e1_v[None, t0:t1, :])
            v = np.einsum("k,ptk->pt", ray_dir, q) * inv_det_v[None, t0:t1]
            t = np.einsum("ptk,tk->pt", q, e2_v[t0:t1]) * inv_det_v[None, t0:t1]
            hits = (t > eps) & (u >= 0.0) & (v >= 0.0) & (u + v <= 1.0)
            counts += np.sum(hits, axis=1)
        hit_counts[p0:p1] = counts

    inside[cand_indices] = (hit_counts % 2) == 1
    return inside


def _closest_points_on_triangles(points: np.ndarray, triangles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized exact closest point from P points to matching P triangles (Ericson, RTCD 5.1.5)."""
    a = triangles[:, 0, :]
    b = triangles[:, 1, :]
    c = triangles[:, 2, :]

    ab = b - a
    ac = c - a
    ap = points - a

    d1 = np.einsum("ij,ij->i", ab, ap)
    d2 = np.einsum("ij,ij->i", ac, ap)

    bp = points - b
    d3 = np.einsum("ij,ij->i", ab, bp)
    d4 = np.einsum("ij,ij->i", ac, bp)

    cp = points - c
    d5 = np.einsum("ij,ij->i", ab, cp)
    d6 = np.einsum("ij,ij->i", ac, cp)

    closest = np.empty_like(points)
    done = np.zeros(len(points), dtype=bool)

    # Region A
    m = (d1 <= 0.0) & (d2 <= 0.0)
    closest[m] = a[m]
    done |= m

    # Region B
    m = ~done & (d3 >= 0.0) & (d4 <= d3)
    closest[m] = b[m]
    done |= m

    # Edge AB
    vc = d1 * d4 - d3 * d2
    m = ~done & (vc <= 0.0) & (d1 >= 0.0) & (d3 <= 0.0)
    if np.any(m):
        denom = np.where((d1[m] - d3[m]) != 0.0, d1[m] - d3[m], 1.0)
        v = d1[m] / denom
        closest[m] = a[m] + v[:, None] * ab[m]
        done |= m

    # Region C
    m = ~done & (d6 >= 0.0) & (d5 <= d6)
    closest[m] = c[m]
    done |= m

    # Edge AC
    vb = d5 * d2 - d1 * d6
    m = ~done & (vb <= 0.0) & (d2 >= 0.0) & (d6 <= 0.0)
    if np.any(m):
        denom = np.where((d2[m] - d6[m]) != 0.0, d2[m] - d6[m], 1.0)
        w = d2[m] / denom
        closest[m] = a[m] + w[:, None] * ac[m]
        done |= m

    # Edge BC
    va = d3 * d6 - d5 * d4
    m = ~done & (va <= 0.0) & ((d4 - d3) >= 0.0) & ((d5 - d6) >= 0.0)
    if np.any(m):
        num = d4[m] - d3[m]
        den = (d4[m] - d3[m]) + (d5[m] - d6[m])
        den = np.where(den != 0.0, den, 1.0)
        w = num / den
        closest[m] = b[m] + w[:, None] * (c[m] - b[m])
        done |= m

    # Interior face region
    m = ~done
    if np.any(m):
        denom = va[m] + vb[m] + vc[m]
        safe_denom = np.where(np.abs(denom) > 1e-18, denom, 1.0)
        v = vb[m] / safe_denom
        w = vc[m] / safe_denom
        closest[m] = a[m] + v[:, None] * ab[m] + w[:, None] * ac[m]

    dists = np.linalg.norm(points - closest, axis=1)
    return closest, dists


def _exact_points_to_mesh_distance(
    points: np.ndarray,
    mesh: trimesh.Trimesh,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, str]:
    """Compute exact shortest distance and closest surface point from each point to mesh."""
    n_pts = len(points)
    tris = np.asarray(mesh.triangles, dtype=np.float64)
    n_tris = len(tris)

    if n_tris <= 600:
        # Exact all-pairs vectorized check for small/medium CAD meshes (very fast)
        best_dist = np.full(n_pts, np.inf, dtype=np.float64)
        best_cp = np.zeros((n_pts, 3), dtype=np.float64)
        best_fi = np.full(n_pts, -1, dtype=np.int64)
        for fi in range(n_tris):
            tri_rep = np.broadcast_to(tris[fi : fi + 1], (n_pts, 3, 3))
            cp, d = _closest_points_on_triangles(points, tri_rep)
            imp = d < best_dist
            if np.any(imp):
                best_dist[imp] = d[imp]
                best_cp[imp] = cp[imp]
                best_fi[imp] = fi
        return best_dist, best_cp, best_fi, "exact_numpy"

    # cKDTree candidate pruning over triangle centroids + vertices for larger meshes
    centroids = np.asarray(mesh.triangles_center, dtype=np.float64)
    tree = cKDTree(centroids)
    k = min(32, n_tris)
    _, cand_idx = tree.query(points, k=k)
    if cand_idx.ndim == 1:
        cand_idx = cand_idx[:, None]

    best_dist = np.full(n_pts, np.inf, dtype=np.float64)
    best_cp = np.zeros((n_pts, 3), dtype=np.float64)
    best_fi = np.full(n_pts, -1, dtype=np.int64)
    for col in range(cand_idx.shape[1]):
        fis = cand_idx[:, col]
        cp, d = _closest_points_on_triangles(points, tris[fis])
        imp = d < best_dist
        if np.any(imp):
            best_dist[imp] = d[imp]
            best_cp[imp] = cp[imp]
            best_fi[imp] = fis[imp]
    return best_dist, best_cp, best_fi, "ckdtree_exact_numpy"


def _sample_vertices_and_surface(mesh: trimesh.Trimesh, max_samples: int, seed: int) -> np.ndarray:
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    if len(verts) <= max_samples:
        remaining = max_samples - len(verts)
        if remaining > 0:
            surf_pts, _, _ = _sample_surface_interior(mesh, remaining, seed=seed, edge_margin=0.05)
            return np.vstack([verts, surf_pts])
        return verts
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(verts), size=max_samples, replace=False)
    return verts[idx]


def analyze_mesh_overhangs(
    mesh_or_path: trimesh.Trimesh | trimesh.Scene | str | Path,
    *,
    build_dir: Sequence[float] = (0, 0, 1),
    max_overhang_deg: float = 45.0,
) -> dict[str, Any]:
    """Compute per-face overhang angles relative to build_dir and DfAM severity colors."""
    mesh = _load_mesh(mesh_or_path)
    u = _unit_vector(build_dir)
    if max_overhang_deg <= 0.0 or max_overhang_deg > 90.0:
        raise ValueError(f"max_overhang_deg must be in (0, 90], got {max_overhang_deg}.")

    normals = np.asarray(mesh.face_normals, dtype=np.float64)
    areas = np.asarray(mesh.area_faces, dtype=np.float64)
    centers = np.asarray(mesh.triangles_center, dtype=np.float64)

    dots = np.clip(normals @ u, -1.0, 1.0)
    # Standard DfAM overhang angle measured from vertical: 0=vertical/upward, 90=flat horizontal downward
    overhang_deg = np.degrees(np.arcsin(np.clip(-dots, 0.0, 1.0)))

    caution_deg = max(0.0, float(max_overhang_deg) * 0.7)
    steep_mask = overhang_deg > float(max_overhang_deg)
    caution_mask = (overhang_deg > caution_deg) & ~steep_mask
    safe_mask = ~steep_mask & ~caution_mask

    # Identify faces resting flat on the build plate plane
    min_proj = float(np.min(np.asarray(mesh.vertices, dtype=np.float64) @ u))
    center_proj = centers @ u
    plate_eps = max(1e-3, _bbox_diag(mesh) * 1e-4)
    on_build_plate = (np.abs(center_proj - min_proj) <= plate_eps) & (dots < -0.99)
    unsupported_steep = steep_mask & ~on_build_plate

    total_area = float(areas.sum())
    safe_area = float(areas[safe_mask].sum())
    caution_area = float(areas[caution_mask].sum())
    steep_area = float(areas[steep_mask].sum())
    unsupported_steep_area = float(areas[unsupported_steep].sum())

    colors = np.zeros((len(mesh.faces), 3), dtype=np.uint8)
    colors[safe_mask] = _COLOR_SAFE_GREEN
    colors[caution_mask] = _COLOR_CAUTION_YELLOW
    colors[steep_mask] = _COLOR_ERROR_RED

    severity: list[str] = []
    for is_steep, is_caut in zip(steep_mask, caution_mask, strict=True):
        if is_steep:
            severity.append("steep")
        elif is_caut:
            severity.append("caution")
        else:
            severity.append("safe")

    return {
        "face_count": int(len(mesh.faces)),
        "total_area_mm2": round(total_area, 4),
        "build_dir": [round(float(v), 6) for v in u],
        "max_overhang_deg": float(max_overhang_deg),
        "caution_overhang_deg": round(caution_deg, 3),
        "max_detected_overhang_deg": round(float(overhang_deg.max()), 3),
        "safe_face_count": int(np.count_nonzero(safe_mask)),
        "caution_face_count": int(np.count_nonzero(caution_mask)),
        "steep_face_count": int(np.count_nonzero(steep_mask)),
        "safe_area_mm2": round(safe_area, 4),
        "caution_area_mm2": round(caution_area, 4),
        "steep_area_mm2": round(steep_area, 4),
        "steep_area_fraction": round(steep_area / total_area, 6) if total_area > 0 else 0.0,
        "unsupported_steep_face_count": int(np.count_nonzero(unsupported_steep)),
        "unsupported_steep_area_mm2": round(unsupported_steep_area, 4),
        "unsupported_steep_area_fraction": round(unsupported_steep_area / total_area, 6) if total_area > 0 else 0.0,
        "overhang_angles_deg": [round(float(a), 3) for a in overhang_deg],
        "face_severity": severity,
        "face_colors": colors.tolist(),
    }


def analyze_mesh_wall_thickness(
    mesh_or_path: trimesh.Trimesh | trimesh.Scene | str | Path,
    *,
    min_wall_mm: float = 1.2,
    max_samples: int = 600,
) -> dict[str, Any]:
    """Estimate local wall thickness by inward ray-casting along surface normals."""
    mesh = _load_mesh(mesh_or_path)
    if min_wall_mm <= 0.0:
        raise ValueError(f"min_wall_mm must be > 0, got {min_wall_mm}.")

    pts, normals, face_idx = _sample_surface_interior(mesh, max_samples=max_samples, seed=42, edge_margin=0.15)
    ray_dirs = -normals
    eps = max(1e-5, _bbox_diag(mesh) * 1e-6)
    origins = pts + ray_dirs * eps

    dists, _hit_faces, backend = _ray_triangle_first_hit(
        origins=origins,
        directions=ray_dirs,
        source_faces=face_idx,
        mesh=mesh,
        eps=eps,
        prefer_exit_normals=True,
    )
    # Compensate for the inward ray start offset
    measured = dists + eps
    valid_mask = np.isfinite(dists)
    valid_vals = measured[valid_mask]

    if len(valid_vals) > 0:
        t_min = float(np.min(valid_vals))
        t_p5 = float(np.percentile(valid_vals, 5))
        t_med = float(np.median(valid_vals))
        t_max = float(np.max(valid_vals))
        thin_count = int(np.count_nonzero(valid_vals < float(min_wall_mm)))
        thin_frac = thin_count / float(len(valid_vals))
    else:
        t_min = t_p5 = t_med = t_max = None
        thin_count = 0
        thin_frac = 0.0

    # Aggregate minimum wall thickness per face for heatmap coloring
    n_faces = len(mesh.faces)
    face_min = np.full(n_faces, np.inf, dtype=np.float64)
    for fi, d, ok in zip(face_idx, measured, valid_mask, strict=True):
        if ok and d < face_min[fi]:
            face_min[fi] = d

    colors = np.tile(np.array(_COLOR_UNKNOWN_SLATE, dtype=np.uint8), (n_faces, 1))
    has_face_val = np.isfinite(face_min)
    colors[has_face_val & (face_min >= float(min_wall_mm) * 1.5)] = _COLOR_SAFE_GREEN
    colors[has_face_val & (face_min >= float(min_wall_mm)) & (face_min < float(min_wall_mm) * 1.5)] = _COLOR_WARNING_ORANGE
    colors[has_face_val & (face_min < float(min_wall_mm))] = _COLOR_ERROR_RED

    face_thickness_out: list[float | None] = [
        round(float(v), 4) if np.isfinite(v) else None for v in face_min
    ]
    sample_thickness_out: list[float | None] = [
        round(float(v), 4) if ok else None for v, ok in zip(measured, valid_mask, strict=True)
    ]

    return {
        "backend": backend,
        "min_wall_mm": float(min_wall_mm),
        "sample_count": int(len(pts)),
        "valid_hit_count": int(np.count_nonzero(valid_mask)),
        "miss_count": int(np.count_nonzero(~valid_mask)),
        "measured_min_mm": round(t_min, 4) if t_min is not None else None,
        "measured_p5_mm": round(t_p5, 4) if t_p5 is not None else None,
        "measured_median_mm": round(t_med, 4) if t_med is not None else None,
        "measured_max_mm": round(t_max, 4) if t_max is not None else None,
        "thin_sample_count": thin_count,
        "thin_sample_fraction": round(thin_frac, 6),
        "sample_points_mm": [[round(float(c), 4) for c in p] for p in pts],
        "sample_thickness_mm": sample_thickness_out,
        "sample_face_indices": [int(i) for i in face_idx],
        "face_thickness_mm": face_thickness_out,
        "face_colors": colors.tolist(),
    }


def analyze_pair_clearances(
    mesh_a_or_path: trimesh.Trimesh | trimesh.Scene | str | Path,
    mesh_b_or_path: trimesh.Trimesh | trimesh.Scene | str | Path,
    *,
    target_clearance_mm: float = 0.25,
    max_samples: int = 400,
    include_face_colors: bool = True,
) -> dict[str, Any]:
    """Compute closest surface distance, penetration/collision checks, and tight-clearance stats."""
    mesh_a = _load_mesh(mesh_a_or_path)
    mesh_b = _load_mesh(mesh_b_or_path)
    if target_clearance_mm < 0.0:
        raise ValueError(f"target_clearance_mm must be >= 0, got {target_clearance_mm}.")
    if max_samples < 2:
        raise ValueError(f"max_samples must be >= 2, got {max_samples}.")

    per_side = max(1, max_samples // 2)
    pts_a = _sample_vertices_and_surface(mesh_a, per_side, seed=101)
    pts_b = _sample_vertices_and_surface(mesh_b, max_samples - len(pts_a) if len(pts_a) < per_side else per_side, seed=202)

    dists_a, cp_b_for_a, fi_b_for_a, backend_a = _exact_points_to_mesh_distance(pts_a, mesh_b)
    dists_b, cp_a_for_b, fi_a_for_b, backend_b = _exact_points_to_mesh_distance(pts_b, mesh_a)

    # Signed inside/outside containment detects overlapping and fully nested solids
    inside_a_in_b = _points_inside_mesh(pts_a, mesh_b) if mesh_b.is_watertight else np.zeros(len(pts_a), dtype=bool)
    inside_b_in_a = _points_inside_mesh(pts_b, mesh_a) if mesh_a.is_watertight else np.zeros(len(pts_b), dtype=bool)

    signed_a = np.where(inside_a_in_b, -dists_a, dists_a)
    signed_b = np.where(inside_b_in_a, -dists_b, dists_b)
    unsigned_a = np.where(inside_a_in_b, 0.0, dists_a)
    unsigned_b = np.where(inside_b_in_a, 0.0, dists_b)

    all_unsigned = np.concatenate([unsigned_a, unsigned_b])
    all_signed = np.concatenate([signed_a, signed_b])

    touch_eps = 1e-4
    colliding_a = inside_a_in_b | (unsigned_a <= touch_eps)
    colliding_b = inside_b_in_a | (unsigned_b <= touch_eps)
    colliding_count = int(np.count_nonzero(colliding_a) + np.count_nonzero(colliding_b))

    tight_a = ~colliding_a & (unsigned_a < float(target_clearance_mm))
    tight_b = ~colliding_b & (unsigned_b < float(target_clearance_mm))
    tight_count = int(np.count_nonzero(tight_a) + np.count_nonzero(tight_b))

    # Closest pair across both directions
    idx_min_a = int(np.argmin(signed_a))
    idx_min_b = int(np.argmin(signed_b))
    if signed_a[idx_min_a] <= signed_b[idx_min_b]:
        closest_pt_a = pts_a[idx_min_a]
        closest_pt_b = cp_b_for_a[idx_min_a]
    else:
        closest_pt_a = cp_a_for_b[idx_min_b]
        closest_pt_b = pts_b[idx_min_b]

    has_collision = colliding_count > 0
    if has_collision:
        status = "collision"
    elif tight_count > 0:
        status = "tight"
    else:
        status = "ok"

    backend = backend_a if backend_a == backend_b else f"{backend_a}+{backend_b}"

    result: dict[str, Any] = {
        "backend": backend,
        "status": status,
        "has_collision": has_collision,
        "target_clearance_mm": float(target_clearance_mm),
        "sample_count": int(len(all_unsigned)),
        "min_distance_mm": round(float(np.min(all_unsigned)), 5),
        "min_signed_distance_mm": round(float(np.min(all_signed)), 5),
        "p5_distance_mm": round(float(np.percentile(all_unsigned, 5)), 5),
        "median_distance_mm": round(float(np.median(all_unsigned)), 5),
        "max_distance_mm": round(float(np.max(all_unsigned)), 5),
        "colliding_count": colliding_count,
        "tight_count": tight_count,
        "inside_point_count": int(np.count_nonzero(inside_a_in_b) + np.count_nonzero(inside_b_in_a)),
        "closest_point_a_mm": [round(float(v), 4) for v in closest_pt_a],
        "closest_point_b_mm": [round(float(v), 4) for v in closest_pt_b],
    }

    if include_face_colors:
        colors_a = np.tile(np.array(_COLOR_SAFE_GREEN, dtype=np.uint8), (len(mesh_a.faces), 1))
        colors_b = np.tile(np.array(_COLOR_SAFE_GREEN, dtype=np.uint8), (len(mesh_b.faces), 1))

        # Map mesh A sample distances onto mesh A faces via closest face index from B->A + A sample proximity
        _, _, a_face_of_a, _ = _exact_points_to_mesh_distance(pts_a, mesh_a)
        for fi, is_col, is_tight in zip(a_face_of_a, colliding_a, tight_a, strict=True):
            if fi >= 0:
                if is_col:
                    colors_a[fi] = _COLOR_ERROR_RED
                elif is_tight and not np.array_equal(colors_a[fi], _COLOR_ERROR_RED):
                    colors_a[fi] = _COLOR_TIGHT_PURPLE
        for fi, is_col, is_tight in zip(fi_a_for_b, colliding_b, tight_b, strict=True):
            if fi >= 0:
                if is_col:
                    colors_a[fi] = _COLOR_ERROR_RED
                elif is_tight and not np.array_equal(colors_a[fi], _COLOR_ERROR_RED):
                    colors_a[fi] = _COLOR_TIGHT_PURPLE

        _, _, b_face_of_b, _ = _exact_points_to_mesh_distance(pts_b, mesh_b)
        for fi, is_col, is_tight in zip(b_face_of_b, colliding_b, tight_b, strict=True):
            if fi >= 0:
                if is_col:
                    colors_b[fi] = _COLOR_ERROR_RED
                elif is_tight and not np.array_equal(colors_b[fi], _COLOR_ERROR_RED):
                    colors_b[fi] = _COLOR_TIGHT_PURPLE
        for fi, is_col, is_tight in zip(fi_b_for_a, colliding_a, tight_a, strict=True):
            if fi >= 0:
                if is_col:
                    colors_b[fi] = _COLOR_ERROR_RED
                elif is_tight and not np.array_equal(colors_b[fi], _COLOR_ERROR_RED):
                    colors_b[fi] = _COLOR_TIGHT_PURPLE

        result["face_colors_a"] = colors_a.tolist()
        result["face_colors_b"] = colors_b.tolist()

    return result


def _camera_basis(view_name: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    key = view_name.strip().lower()
    if key not in _CAMERA_DIRS:
        raise ValueError(f"Unsupported view '{view_name}'. Supported: {sorted(_CAMERA_DIRS.keys())}")
    fwd_raw, up_hint_raw = _CAMERA_DIRS[key]
    forward = _unit_vector(fwd_raw)  # from target toward camera
    up_hint = _unit_vector(up_hint_raw)
    right = np.cross(up_hint, forward)
    if np.linalg.norm(right) < 1e-6:
        up_hint = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        right = np.cross(up_hint, forward)
    right = right / np.linalg.norm(right)
    up = np.cross(forward, right)
    up = up / np.linalg.norm(up)
    return right, up, forward


def _rasterize_mesh_view(
    mesh: trimesh.Trimesh,
    face_colors: np.ndarray,
    view_name: str,
    width: int = 520,
    height: int = 420,
    *,
    bg_color: tuple[int, int, int] = _VIEW_BG,
) -> Image.Image:
    """Headless pure-NumPy orthographic z-buffer triangle rasterizer with silhouette outlines."""
    right, up, forward = _camera_basis(view_name)

    verts = np.asarray(mesh.vertices, dtype=np.float64)
    center = 0.5 * (mesh.bounds[0] + mesh.bounds[1])
    rel = verts - center

    vx = rel @ right
    vy = rel @ up
    vz = rel @ forward

    # Compute screen fit using projected extents with margin
    min_x, max_x = float(vx.min()), float(vx.max())
    min_y, max_y = float(vy.min()), float(vy.max())
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    pad_frac = 0.84
    scale = min((width * pad_frac) / span_x, (height * pad_frac) / span_y)
    mid_x = 0.5 * (min_x + max_x)
    mid_y = 0.5 * (min_y + max_y)

    sx = (vx - mid_x) * scale + width * 0.5
    sy = (mid_y - vy) * scale + height * 0.5  # flip Y for image coordinates

    # Directional headlight + subtle fill light for crisp 3D depth reading
    key_light = _unit_vector(0.35 * right + 0.45 * up + 0.82 * forward)
    fill_light = _unit_vector(-0.55 * right - 0.25 * up + 0.80 * forward)
    normals = np.asarray(mesh.face_normals, dtype=np.float64)
    n_key = np.maximum(0.0, normals @ key_light)
    n_fill = np.maximum(0.0, normals @ fill_light)
    if not mesh.is_watertight:
        n_key = np.abs(normals @ key_light)
        n_fill = np.abs(normals @ fill_light)
    shade = np.clip(0.34 + 0.54 * n_key + 0.16 * n_fill, 0.28, 1.08)

    shaded_colors = np.clip(face_colors.astype(np.float32) * shade[:, None], 0, 255).astype(np.uint8)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    view_dot = normals @ forward

    zbuf = np.full((height, width), -np.inf, dtype=np.float32)
    rgb = np.empty((height, width, 3), dtype=np.uint8)
    rgb[:, :] = bg_color
    hit_mask = np.zeros((height, width), dtype=bool)
    cull_backfaces = bool(mesh.is_watertight)

    for fi in range(len(faces)):
        if cull_backfaces and view_dot[fi] < -1e-6:
            continue
        i0, i1, i2 = faces[fi]
        x0, y0, z0 = sx[i0], sy[i0], vz[i0]
        x1, y1, z1 = sx[i1], sy[i1], vz[i1]
        x2, y2, z2 = sx[i2], sy[i2], vz[i2]

        denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(denom) < 1e-6:
            continue
        inv_denom = 1.0 / denom

        bx0 = max(0, int(np.floor(min(x0, x1, x2))))
        bx1 = min(width - 1, int(np.ceil(max(x0, x1, x2))))
        by0 = max(0, int(np.floor(min(y0, y1, y2))))
        by1 = min(height - 1, int(np.ceil(max(y0, y1, y2))))
        if bx1 < bx0 or by1 < by0:
            continue

        xs = np.arange(bx0, bx1 + 1, dtype=np.float32) + 0.5
        ys = np.arange(by0, by1 + 1, dtype=np.float32) + 0.5
        px, py = np.meshgrid(xs, ys)

        w0 = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) * inv_denom
        w1 = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) * inv_denom
        w2 = 1.0 - w0 - w1

        inside = (w0 >= -1e-5) & (w1 >= -1e-5) & (w2 >= -1e-5)
        if not np.any(inside):
            continue

        z_interp = (w0 * z0 + w1 * z1 + w2 * z2).astype(np.float32)
        z_patch = zbuf[by0 : by1 + 1, bx0 : bx1 + 1]
        update = inside & (z_interp > z_patch)
        if np.any(update):
            z_patch[update] = z_interp[update]
            rgb_patch = rgb[by0 : by1 + 1, bx0 : bx1 + 1]
            rgb_patch[update] = shaded_colors[fi]
            hit_patch = hit_mask[by0 : by1 + 1, bx0 : bx1 + 1]
            hit_patch[update] = True

    # Crisp silhouette + depth-jump edge lines for instant CAD readability
    if np.any(hit_mask):
        edge = np.zeros_like(hit_mask)
        edge[:, 1:] |= hit_mask[:, 1:] != hit_mask[:, :-1]
        edge[1:, :] |= hit_mask[1:, :] != hit_mask[:-1, :]
        diag = max(_bbox_diag(mesh), 1e-6)
        z_thresh = float(diag * 0.03)
        z_safe = np.where(hit_mask, zbuf, 0.0)
        both_x = hit_mask[:, 1:] & hit_mask[:, :-1]
        both_y = hit_mask[1:, :] & hit_mask[:-1, :]
        edge[:, 1:] |= both_x & (np.abs(z_safe[:, 1:] - z_safe[:, :-1]) > z_thresh)
        edge[1:, :] |= both_y & (np.abs(z_safe[1:, :] - z_safe[:-1, :]) > z_thresh)
        rgb[edge] = (14, 18, 26)

    return Image.fromarray(rgb, mode="RGB")


def render_mesh_heatmap_sheet(
    mesh_path: str | Path,
    output_path: str | Path,
    *,
    mode: str = "overhang",
    build_dir: Sequence[float] = (0, 0, 1),
    min_wall_mm: float = 1.2,
    max_overhang_deg: float = 45.0,
    views: Sequence[str] = ("iso", "front", "top", "right"),
    secondary_mesh_path: str | Path | None = None,
    target_clearance_mm: float = 0.25,
    resolution: tuple[int, int] = (520, 420),
) -> dict[str, Any]:
    """Render a multi-view pure-NumPy physics/DfAM heatmap PNG contact sheet."""
    mesh = _load_mesh(mesh_path)
    norm_mode = mode.strip().lower()
    rw, rh = int(resolution[0]), int(resolution[1])

    extents = mesh.bounds[1] - mesh.bounds[0]
    scale_label = f"bbox {extents[0]:.1f} x {extents[1]:.1f} x {extents[2]:.1f} mm"
    render_mesh = mesh

    if norm_mode == "overhang":
        res = analyze_mesh_overhangs(mesh, build_dir=build_dir, max_overhang_deg=max_overhang_deg)
        face_colors = np.asarray(res["face_colors"], dtype=np.uint8)
        legend = [
            {"label": f"Safe <= {res['caution_overhang_deg']:.0f} deg", "color": _COLOR_SAFE_GREEN},
            {"label": f"Caution <= {max_overhang_deg:.0f} deg", "color": _COLOR_CAUTION_YELLOW},
            {"label": f"Steep > {max_overhang_deg:.0f} deg", "color": _COLOR_ERROR_RED},
        ]
        summary_sub = f"steep {res['steep_area_fraction'] * 100:.1f}% | max {res['max_detected_overhang_deg']:.0f} deg"
        title = f"Overhang Heatmap  ({summary_sub})"
        analysis_summary = {k: v for k, v in res.items() if k not in {"overhang_angles_deg", "face_severity", "face_colors"}}

    elif norm_mode == "wall_thickness":
        res = analyze_mesh_wall_thickness(mesh, min_wall_mm=min_wall_mm)
        face_colors = np.asarray(res["face_colors"], dtype=np.uint8)
        legend = [
            {"label": f"OK >= {min_wall_mm * 1.5:.2f} mm", "color": _COLOR_SAFE_GREEN},
            {"label": f"Borderline >= {min_wall_mm:.2f} mm", "color": _COLOR_WARNING_ORANGE},
            {"label": f"Thin < {min_wall_mm:.2f} mm", "color": _COLOR_ERROR_RED},
            {"label": "Unmeasured", "color": _COLOR_UNKNOWN_SLATE},
        ]
        med_str = f"{res['measured_median_mm']:.2f}" if res["measured_median_mm"] is not None else "n/a"
        min_str = f"{res['measured_min_mm']:.2f}" if res["measured_min_mm"] is not None else "n/a"
        summary_sub = f"min {min_str} mm | med {med_str} mm | thin {res['thin_sample_fraction'] * 100:.1f}%"
        title = f"Wall Thickness Heatmap  ({summary_sub})"
        analysis_summary = {
            k: v
            for k, v in res.items()
            if k not in {"sample_points_mm", "sample_thickness_mm", "sample_face_indices", "face_thickness_mm", "face_colors"}
        }

    elif norm_mode == "clearance":
        if secondary_mesh_path is None:
            raise ValueError("mode='clearance' requires secondary_mesh_path.")
        mesh_b = _load_mesh(secondary_mesh_path)
        res = analyze_pair_clearances(mesh, mesh_b, target_clearance_mm=target_clearance_mm)
        colors_a = np.asarray(res["face_colors_a"], dtype=np.uint8)
        colors_b = np.asarray(res["face_colors_b"], dtype=np.uint8)
        render_mesh = trimesh.util.concatenate([mesh, mesh_b])
        face_colors = np.vstack([colors_a, colors_b])
        extents = render_mesh.bounds[1] - render_mesh.bounds[0]
        scale_label = f"bbox {extents[0]:.1f} x {extents[1]:.1f} x {extents[2]:.1f} mm"
        legend = [
            {"label": f"OK >= {target_clearance_mm:.2f} mm", "color": _COLOR_SAFE_GREEN},
            {"label": f"Tight < {target_clearance_mm:.2f} mm", "color": _COLOR_TIGHT_PURPLE},
            {"label": "Collision / Touch", "color": _COLOR_ERROR_RED},
        ]
        summary_sub = f"min {res['min_distance_mm']:.3f} mm | {res['status']}"
        title = f"Pair Clearance Heatmap  ({summary_sub})"
        analysis_summary = {k: v for k, v in res.items() if k not in {"face_colors_a", "face_colors_b"}}

    elif norm_mode == "combined":
        oh = analyze_mesh_overhangs(mesh, build_dir=build_dir, max_overhang_deg=max_overhang_deg)
        wt = analyze_mesh_wall_thickness(mesh, min_wall_mm=min_wall_mm)
        face_colors = np.tile(np.array(_COLOR_SAFE_GREEN, dtype=np.uint8), (len(mesh.faces), 1))
        for fi, sev in enumerate(oh["face_severity"]):
            if sev in ("caution", "steep"):
                face_colors[fi] = _COLOR_WARNING_ORANGE
        for fi, t in enumerate(wt["face_thickness_mm"]):
            if t is not None and t < float(min_wall_mm):
                face_colors[fi] = _COLOR_ERROR_RED
        legend = [
            {"label": "OK", "color": _COLOR_SAFE_GREEN},
            {"label": f"Overhang > {oh['caution_overhang_deg']:.0f} deg", "color": _COLOR_WARNING_ORANGE},
            {"label": f"Thin Wall < {min_wall_mm:.2f} mm", "color": _COLOR_ERROR_RED},
        ]
        summary_sub = f"steep {oh['steep_area_fraction'] * 100:.1f}% | thin {wt['thin_sample_fraction'] * 100:.1f}%"
        title = f"DfAM Combined Heatmap  ({summary_sub})"
        analysis_summary = {
            "overhang": {k: v for k, v in oh.items() if k not in {"overhang_angles_deg", "face_severity", "face_colors"}},
            "wall_thickness": {
                k: v
                for k, v in wt.items()
                if k not in {"sample_points_mm", "sample_thickness_mm", "sample_face_indices", "face_thickness_mm", "face_colors"}
            },
        }
    else:
        raise ValueError(f"Unsupported heatmap mode '{mode}'. Use 'overhang', 'wall_thickness', 'clearance', or 'combined'.")

    panels: list[dict[str, Any]] = []
    for v in views:
        img = _rasterize_mesh_view(render_mesh, face_colors, view_name=v, width=rw, height=rh)
        panels.append({"image": img, "label": str(v).upper()})

    cols = 2 if len(panels) >= 2 else 1
    out_path = build_labeled_contact_sheet(
        panels,
        output_path,
        cols=cols,
        title=title,
        legend=legend,
        scale_label=scale_label,
        triad_labels=("X", "Y", "Z"),
    )

    return {
        "output_path": str(out_path),
        "mode": norm_mode,
        "views": [str(v) for v in views],
        "mesh_stats": {
            "vertices": int(len(render_mesh.vertices)),
            "faces": int(len(render_mesh.faces)),
            "watertight": bool(mesh.is_watertight),
            "bbox_mm": [round(float(x), 4) for x in extents],
        },
        "legend": legend,
        "summary": summary_sub,
        "analysis": analysis_summary,
    }


def cleanup_temp_exports(paths: Iterable[str | Path]) -> dict[str, list[str]]:
    """Safely remove temporary exported STL/STEP/image files without raising on missing files."""
    deleted: list[str] = []
    missing: list[str] = []
    errors: list[str] = []

    for raw in paths:
        p = Path(raw)
        try:
            if not p.exists() and not p.is_symlink():
                missing.append(str(p))
                continue
            if p.is_dir():
                errors.append(f"{p}: refused to delete directory")
                continue
            p.unlink()
            deleted.append(str(p))
        except OSError as exc:
            errors.append(f"{p}: {exc}")

    return {"deleted": deleted, "missing": missing, "errors": errors}


__all__ = [
    "analyze_mesh_overhangs",
    "analyze_mesh_wall_thickness",
    "analyze_pair_clearances",
    "render_mesh_heatmap_sheet",
    "cleanup_temp_exports",
]
