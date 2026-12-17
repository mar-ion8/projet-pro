"""
Détection de cibles GCP circulaires "maison" (disque clair, trou noir central,
secteurs sombres) avec OpenCV + numpy uniquement. Robuste à la perspective.

Principe
1. Seuillage d'Otsu -> masque des zones claires.
2. Les trous de ce masque sont des candidats : on garde ceux qui sont
   elliptiques (un cercle vu en perspective est une ellipse) et entourés d'un
   anneau blanc. C'est la signature du trou noir central d'une cible. Les
   secteurs (en arc) et les objets quelconques sont écartés.
3. Le centre de l'ellipse du trou donne le point GCP en sub-pixel.
4. Signature : profil clair/sombre sur l'anneau des secteurs, échantillonné
   dans le repère de l'ellipse (donc corrigé de la perspective locale) et
   rendu invariant à la rotation, pour distinguer les cibles entre elles.

Usage
    python detect_gcp.py image.jpg
    python detect_gcp.py image.jpg --out resultat.png --csv gcp.csv
"""

import argparse
import csv
import sys

import cv2
import numpy as np


def binarize(gray):
    """Masque binaire des zones claires (Otsu après léger flou)."""
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    _, bw = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return bw


def ellipse_points(ell, k, n):
    """n points sur l'ellipse `ell` (cv2.fitEllipse) agrandie d'un facteur k."""
    (cx, cy), (w, h), ang = ell
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    a, b = k * w / 2.0, k * h / 2.0
    th = np.deg2rad(ang)
    x = a * np.cos(t)
    y = b * np.sin(t)
    px = cx + x * np.cos(th) - y * np.sin(th)
    py = cy + x * np.sin(th) + y * np.cos(th)
    return px.astype(np.float32), py.astype(np.float32)


def sample(img, px, py):
    return cv2.remap(img, px.reshape(1, -1), py.reshape(1, -1), cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_CONSTANT, borderValue=0).ravel()


def find_holes(bw, min_diam=4, max_diam=400):
    """Candidats : trous elliptiques à l'intérieur des zones claires."""
    contours, hier = cv2.findContours(bw, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if hier is None:
        return []
    cands = []
    for c, h in zip(contours, hier[0]):
        if h[3] == -1 or len(c) < 8:  # on ne garde que les trous
            continue
        area = cv2.contourArea(c)
        perim = cv2.arcLength(c, True)
        if perim == 0:
            continue
        circ = 4 * np.pi * area / perim**2
        if circ < 0.7:
            continue
        ell = cv2.fitEllipse(c)
        w, hh = ell[1]
        if not (min_diam <= min(w, hh) and max(w, hh) <= max_diam):
            continue
        if max(w, hh) / max(min(w, hh), 1e-6) > 3.0:
            continue
        cands.append((ell, circ))
    return cands


def ring_is_white(bw, ell, k=1.5, min_frac=0.85):
    """Vrai si l'anneau autour du trou (facteur k) est presque entièrement clair."""
    px, py = ellipse_points(ell, k, 48)
    return float((sample(bw, px, py) > 0).mean()) >= min_frac


def ring_is_isolated(bw, ell, k=5.5, max_frac=0.4):
    """Vrai si, au-delà du bord du disque (facteur k), on retrouve le fond sombre.
    Écarte les trous de lettres, de motifs ou de grandes surfaces claires."""
    px, py = ellipse_points(ell, k, 72)
    return float((sample(bw, px, py) > 0).mean()) <= max_frac


def ring_signature(gray, ell, k=3.0, n=72):
    """
    Profil clair/sombre sur l'anneau des secteurs (facteur k), dans le repère
    de l'ellipse du trou. Invariant à la rotation : (nb_arcs_sombres, code).
    """
    px, py = ellipse_points(ell, k, n)
    vals = sample(gray, px, py).astype(float)
    thr = 0.5 * (np.percentile(vals, 10) + np.percentile(vals, 90))
    bits = (vals < thr).astype(int)
    s = "".join(map(str, bits))
    code = min(s[i:] + s[:i] for i in range(n))
    arcs = int(np.sum((bits == 1) & (np.roll(bits, 1) == 0)))
    return arcs, code


def detect(img, min_diam=4, max_diam=400):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    bw = binarize(gray)
    results = []
    for ell, circ in find_holes(bw, min_diam, max_diam):
        if not ring_is_white(bw, ell) or not ring_is_isolated(bw, ell):
            continue
        (cx, cy), (w, h), _ = ell
        arcs, code = ring_signature(gray, ell)
        if arcs == 0:  # pas de secteurs sombres -> pas notre cible
            continue
        results.append({"x": cx, "y": cy, "radius": 2.0 * k_disc(w, h),
                        "arcs": arcs, "code": code, "ell": ell, "circ": circ})
    results = keep_largest_per_disc(results)
    results.sort(key=lambda t: (round(t["y"] / 50), t["x"]))
    for i, t in enumerate(results, 1):
        t["id"] = i
    return results


def keep_largest_per_disc(results):
    """Un disque = un seul trou central : parmi les candidats proches (moins
    d'un rayon de disque), on garde le plus circulaire, les autres sont des secteurs."""
    def size(t):
        return max(t["ell"][1])
    kept = []
    # le trou central est le plus circulaire ; les secteurs sont en arc
    for t in sorted(results, key=lambda t: t["circ"], reverse=True):
        reach = 7.0 * size(t) / 2.0
        if all(np.hypot(t["x"] - u["x"], t["y"] - u["y"]) > reach for u in kept):
            kept.append(t)
    return kept


def k_disc(w, h):
    """Rayon approximatif du disque (≈ 4.4 x le rayon du trou) pour l'affichage."""
    return 2.2 * (w + h) / 2.0


def draw(img, results):
    out = img.copy()
    for t in results:
        c = (int(round(t["x"])), int(round(t["y"])))
        px, py = ellipse_points(t["ell"], 4.4, 100)
        pts = np.stack([px, py], 1).astype(np.int32).reshape(-1, 1, 2)
        cv2.polylines(out, [pts], True, (0, 255, 0), 2)
        cv2.drawMarker(out, c, (0, 0, 255), cv2.MARKER_CROSS, 24, 2)
        cv2.putText(out, str(t["id"]), (c[0] + 10, c[1] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 0, 255), 2)
    return out


def main():
    ap = argparse.ArgumentParser(description="Détection de cibles GCP circulaires")
    ap.add_argument("image")
    ap.add_argument("--out", default="detection.png", help="image de contrôle")
    ap.add_argument("--csv", default=None, help="export CSV des centres")
    ap.add_argument("--min-diam", type=float, default=4,
                    help="diamètre mini du trou central (px)")
    ap.add_argument("--max-diam", type=float, default=400)
    args = ap.parse_args()

    img = cv2.imread(args.image)  # applique l'orientation EXIF par défaut
    if img is None:
        sys.exit(f"Impossible de lire {args.image}")

    results = detect(img, args.min_diam, args.max_diam)
    print(f"{len(results)} cible(s) détectée(s)")
    for t in results:
        print(f"  #{t['id']}  x={t['x']:.2f}  y={t['y']:.2f}  "
              f"arcs sombres={t['arcs']}")

    cv2.imwrite(args.out, draw(img, results))
    print(f"Image de contrôle : {args.out}")

    if args.csv:
        with open(args.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["id", "x", "y", "arcs", "code"],
                               extrasaction="ignore")
            w.writeheader()
            w.writerows(results)
        print(f"CSV : {args.csv}")


if __name__ == "__main__":
    main()