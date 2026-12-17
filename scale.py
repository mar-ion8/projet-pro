"""
Calage d'un nuage COLMAP (modèle binaire) sur un repère de référence à partir
des cibles circulaires du support.

Étapes
1. Lit cameras.bin / images.bin (lecteur intégré, pas besoin de pycolmap).
2. Détecte les cibles dans chaque image enregistrée (detect_gcp.py).
3. Identifie chaque cible en comparant sa signature de secteurs à celles de
   l'image de référence.
4. Triangule chaque cible dans le repère COLMAP (poses connues, distorsion
   corrigée) avec rejet des observations aberrantes.
5. Estime la similitude (échelle, rotation, translation) COLMAP -> repère de
   référence par Umeyama, et écrit la transformation.

Usage
    python georef_colmap.py --model sparse/0 --images images/ \\
        --reference support.jpeg --targets targets_ref.csv --out calage/

targets_ref.csv : une ligne par cible, DANS L'ORDRE de détection de l'image
de référence (de haut en bas, puis de gauche à droite) :
    name,E,N,U
    haut,-0.005,0.567,0
    centre,0,0,0
    gauche,-0.510,-0.289,0
    droite,0.500,-0.293,0
Remplace les valeurs par tes mesures. Une cible sans signature (cible de fond)
n'est pas gérée ici.
"""

import argparse
import csv
import os
import struct
import sys

import cv2
import numpy as np

import georef

# model_id -> (nom, nombre de paramètres)
CAMERA_MODELS = {
    0: ("SIMPLE_PINHOLE", 3), 1: ("PINHOLE", 4), 2: ("SIMPLE_RADIAL", 4),
    3: ("RADIAL", 5), 4: ("OPENCV", 8), 5: ("OPENCV_FISHEYE", 8),
    6: ("FULL_OPENCV", 12), 7: ("FOV", 5), 8: ("SIMPLE_RADIAL_FISHEYE", 4),
    9: ("RADIAL_FISHEYE", 5), 10: ("THIN_PRISM_FISHEYE", 12),
}


# ----------------------------------------------------------------------------
# Lecture du modèle binaire COLMAP
# ----------------------------------------------------------------------------
def read_cameras_bin(path):
    cams = {}
    with open(path, "rb") as f:
        (n,) = struct.unpack("<Q", f.read(8))
        for _ in range(n):
            cid, mid, w, h = struct.unpack("<iiQQ", f.read(24))
            name, npar = CAMERA_MODELS[mid]
            params = np.array(struct.unpack("<" + "d" * npar, f.read(8 * npar)))
            cams[cid] = {"model": name, "width": w, "height": h, "params": params}
    return cams


def read_images_bin(path):
    imgs = {}
    with open(path, "rb") as f:
        (n,) = struct.unpack("<Q", f.read(8))
        for _ in range(n):
            iid, qw, qx, qy, qz, tx, ty, tz, cid = struct.unpack("<idddddddi", f.read(64))
            name = b""
            while True:
                ch = f.read(1)
                if ch == b"\x00":
                    break
                name += ch
            (n2d,) = struct.unpack("<Q", f.read(8))
            f.seek(24 * n2d, 1)  # on saute les points 2D
            imgs[iid] = {"name": name.decode(), "q": np.array([qw, qx, qy, qz]),
                         "t": np.array([tx, ty, tz]), "camera_id": cid}
    return imgs


def qvec_to_R(q):
    w, x, y, z = q
    return np.array([
        [1 - 2*y*y - 2*z*z, 2*x*y - 2*w*z, 2*x*z + 2*w*y],
        [2*x*y + 2*w*z, 1 - 2*x*x - 2*z*z, 2*y*z - 2*w*x],
        [2*x*z - 2*w*y, 2*y*z + 2*w*x, 1 - 2*x*x - 2*y*y]])


# ----------------------------------------------------------------------------
# Caméras : pixels COLMAP -> coordonnées normalisées (distorsion corrigée)
# ----------------------------------------------------------------------------
def camera_KD(cam):
    m, p = cam["model"], cam["params"]
    if m == "SIMPLE_PINHOLE":
        f, cx, cy = p; return (f, f, cx, cy), np.zeros(4), False
    if m == "PINHOLE":
        fx, fy, cx, cy = p; return (fx, fy, cx, cy), np.zeros(4), False
    if m in ("SIMPLE_RADIAL", "RADIAL"):
        f, cx, cy = p[:3]
        k = list(p[3:]) + [0.0] * (2 - len(p[3:]))
        return (f, f, cx, cy), np.array([k[0], k[1], 0, 0]), False
    if m == "OPENCV":
        fx, fy, cx, cy, k1, k2, p1, p2 = p
        return (fx, fy, cx, cy), np.array([k1, k2, p1, p2]), False
    if m == "FULL_OPENCV":
        fx, fy, cx, cy, k1, k2, p1, p2, k3, k4, k5, k6 = p
        return (fx, fy, cx, cy), np.array([k1, k2, p1, p2, k3, k4, k5, k6]), False
    if m == "OPENCV_FISHEYE":
        fx, fy, cx, cy, k1, k2, k3, k4 = p
        return (fx, fy, cx, cy), np.array([k1, k2, k3, k4]), True
    raise NotImplementedError(f"Modèle de caméra non géré : {m}")


def to_normalized(cam, xy_cv):
    """Pixels OpenCV (centre du pixel = entier) -> coordonnées normalisées.
    COLMAP place l'origine au coin du pixel : +0.5."""
    (fx, fy, cx, cy), D, fisheye = camera_KD(cam)
    K = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1.0]])
    pts = (np.asarray(xy_cv, float).reshape(-1, 1, 2) + 0.5)
    if fisheye:
        out = cv2.fisheye.undistortPoints(pts, K, D)
    else:
        out = cv2.undistortPoints(pts, K, D)
    return out.reshape(-1, 2), 0.5 * (fx + fy)


# ----------------------------------------------------------------------------
# Triangulation et alignement
# ----------------------------------------------------------------------------
def triangulate(obs, imgs, cams, max_err_px=5.0, min_angle_deg=2.0):
    """
    obs : liste de (image_id, (x, y)) pour une même cible.
    Retourne (point 3D, observations retenues, erreur RMS px) ou None.
    """
    rays = []
    for iid, xy in obs:
        im = imgs[iid]
        cam = cams[im["camera_id"]]
        norm, f = to_normalized(cam, [xy])
        xn, yn = norm[0]
        R = qvec_to_R(im["q"])
        C = -R.T @ im["t"]
        d = R.T @ np.array([xn, yn, 1.0])
        rays.append({"iid": iid, "C": C, "d": d / np.linalg.norm(d), "R": R,
                     "t": im["t"], "xn": xn, "yn": yn, "f": f})

    def solve(rs):
        A = np.zeros((3, 3)); b = np.zeros(3)
        for r in rs:
            M = np.eye(3) - np.outer(r["d"], r["d"])
            A += M; b += M @ r["C"]
        return np.linalg.solve(A, b)

    def errors(X, rs):
        e = []
        for r in rs:
            Xc = r["R"] @ X + r["t"]
            if Xc[2] <= 0:
                e.append(1e9); continue
            e.append(np.hypot(Xc[0] / Xc[2] - r["xn"], Xc[1] / Xc[2] - r["yn"]) * r["f"])
        return np.array(e)

    while len(rays) >= 2:
        dirs = np.array([r["d"] for r in rays])
        ang = np.degrees(np.arccos(np.clip(dirs @ dirs.T, -1, 1))).max()
        if ang < min_angle_deg:
            return None
        X = solve(rays)
        e = errors(X, rays)
        if e.max() <= max_err_px:
            return X, [r["iid"] for r in rays], float(np.sqrt(np.mean(e**2)))
        rays.pop(int(np.argmax(e)))  # on retire la pire observation
    return None


def umeyama(src, dst):
    """Similitude dst ≈ s R src + t (moindres carrés)."""
    src, dst = np.asarray(src, float), np.asarray(dst, float)
    mu_s, mu_d = src.mean(0), dst.mean(0)
    S, D = src - mu_s, dst - mu_d
    cov = D.T @ S / len(src)
    U, sig, Vt = np.linalg.svd(cov)
    Sg = np.eye(3)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        Sg[2, 2] = -1
    R = U @ Sg @ Vt
    var_s = (S**2).sum() / len(src)
    s = np.trace(np.diag(sig) @ Sg) / var_s
    t = mu_d - s * R @ mu_s
    return s, R, t


# ----------------------------------------------------------------------------
# Identification des cibles par leur signature
# ----------------------------------------------------------------------------
def cyc_hamming(a, b):
    """Distance de Hamming minimale entre deux codes, à une rotation près."""
    A = np.frombuffer(a.encode(), np.uint8)
    B = np.frombuffer(b.encode(), np.uint8)
    return min(int(np.sum(A != np.roll(B, k))) for k in range(len(B)))


def identify(code, dictionary, max_h, margin):
    """Retourne le nom de la cible, ou None si ambigu / trop différent."""
    d = sorted((cyc_hamming(code, c), n) for n, c in dictionary.items())
    if d[0][0] > max_h:
        return None
    if len(d) > 1 and d[1][0] - d[0][0] < margin:
        return None
    return d[0][1]


def read_targets_csv(path):
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            rows.append((r["name"], np.array([float(r["E"]), float(r["N"]),
                                              float(r.get("U") or 0.0)])))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help="dossier avec cameras.bin, images.bin")
    ap.add_argument("--images", required=True, help="dossier des images du modèle")
    ap.add_argument("--reference", required=True, help="image de référence du support")
    ap.add_argument("--targets", required=True, help="CSV name,E,N,U")
    ap.add_argument("--out", default="calage")
    ap.add_argument("--max-hamming", type=int, default=10)
    ap.add_argument("--margin", type=int, default=4)
    ap.add_argument("--max-err-px", type=float, default=5.0)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    # Dictionnaire de signatures depuis l'image de référence
    ref_img = cv2.imread(args.reference)
    ref_det = georef.detect(ref_img)
    targets = read_targets_csv(args.targets)
    if len(ref_det) != len(targets):
        sys.exit(f"{len(ref_det)} cibles détectées sur la référence, "
                 f"{len(targets)} lignes dans {args.targets}")
    dictionary = {n: d["code"] for (n, _), d in zip(targets, ref_det)}
    ref_xyz = {n: p for n, p in targets}

    cams = read_cameras_bin(os.path.join(args.model, "cameras.bin"))
    imgs = read_images_bin(os.path.join(args.model, "images.bin"))
    print(f"{len(imgs)} images dans le modèle")

    # Détection + identification
    obs = {n: [] for n in dictionary}
    with open(os.path.join(args.out, "observations.csv"), "w", newline="") as fo:
        w = csv.writer(fo); w.writerow(["image", "target", "x", "y"])
        for iid, im in imgs.items():
            img = cv2.imread(os.path.join(args.images, im["name"]))
            if img is None:
                print(f"  image introuvable : {im['name']}"); continue
            for d in georef.detect(img):
                n = identify(d["code"], dictionary, args.max_hamming, args.margin)
                if n is None:
                    continue
                obs[n].append((iid, (d["x"], d["y"])))
                w.writerow([im["name"], n, f"{d['x']:.2f}", f"{d['y']:.2f}"])
    for n, o in obs.items():
        print(f"  {n}: vue dans {len(o)} image(s)")

    # Triangulation
    pts_colmap, pts_ref, names = [], [], []
    for n, o in obs.items():
        if len(o) < 2:
            print(f"  {n}: ignorée (moins de 2 images)"); continue
        res = triangulate(o, imgs, cams, args.max_err_px)
        if res is None:
            print(f"  {n}: triangulation impossible (baseline trop faible ?)"); continue
        X, used, rms = res
        print(f"  {n}: {len(used)}/{len(o)} obs utilisées, erreur reproj. {rms:.2f} px")
        pts_colmap.append(X); pts_ref.append(ref_xyz[n]); names.append(n)

    if len(names) < 3:
        sys.exit("Il faut au moins 3 cibles triangulées pour caler le nuage.")

    # Alignement Sim3
    s, R, t = umeyama(pts_colmap, pts_ref)
    res = [np.linalg.norm(s * R @ p + t - q) for p, q in zip(pts_colmap, pts_ref)]
    print(f"\nÉchelle : {s:.6f}  (1 unité COLMAP = {s:.6f} m)")
    for n, r in zip(names, res):
        print(f"  résidu {n}: {r*1000:.1f} mm")
    print(f"  RMSE : {np.sqrt(np.mean(np.square(res)))*1000:.1f} mm")

    M = np.hstack([s * R, t.reshape(3, 1)])
    np.savetxt(os.path.join(args.out, "transform_3x4.txt"), M, fmt="%.10f")
    np.savetxt(os.path.join(args.out, "transform_4x4.txt"),
               np.vstack([M, [0, 0, 0, 1]]), fmt="%.10f")
    print(f"\nTransformation écrite dans {args.out}/ (3x4 et 4x4, ligne par ligne)")


if __name__ == "__main__":
    main()