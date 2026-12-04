# SPDX-License-Identifier: BSD-3-Clause

"""Run Structure-from-Motion on 360-degree panorama images."""

import argparse
from os import mkdir
from pathlib import Path
import pycolmap

from pano_api import (
    Mapper,
    Matcher,
    PanoramaReconstructionOptions,
    PanoRenderType,
    reconstruct,
)

# --- À modifier ---
INPUT_IMAGE_PATH = Path(r"C:\Users\ambri\Desktop\Master TELENVI\S3\PPro\projet_pro_telenvi_donnees\0_img")
OUTPUT_PATH = Path(r"C:\Users\ambri\Desktop\Master TELENVI\S3\PPro\projet_pro_telenvi_donnees\out_0_img")


USE_GPU = True  # True si tu as un GPU CUDA
# ------------------

def densification(mvs_path, sparse_path, img_path ):

    """
    densification du nuage de points éparse créé en amont
    :param mvs_path: workspace
    :param sparse_path: emplacement des fichiers binaires constituant le nuage de points éparse
    :param img_path: emplacement des images équirectangulaires
    """

    pycolmap.undistort_images(str(mvs_path), str(sparse_path), str(img_path))
    pycolmap.patch_match_stereo(str(mvs_path))
    pycolmap.stereo_fusion(str(mvs_path/ "dense.ply"), str(mvs_path))


def main() -> None:
    OUTPUT_PATH.mkdir(parents=True, exist_ok=True)

    if USE_GPU and not pycolmap.has_cuda:
        raise RuntimeError("pycolmap sans CUDA : installe la wheel +cuda")
    if not (OUTPUT_PATH / "sparse").exists():
        reconstruct(
            INPUT_IMAGE_PATH,
            OUTPUT_PATH,
            PanoramaReconstructionOptions(
                matcher=Matcher.SEQUENTIAL,
                mapper=Mapper.INCREMENTAL,
                render_type=PanoRenderType.PERSPECTIVE_OVERLAPPING,
                random_seed=0,
                num_threads=-1,
                gpu_index="0",
                use_gpu=USE_GPU,
        ),
    )

    densification(OUTPUT_PATH / "dense", OUTPUT_PATH / "sparse" / "1", OUTPUT_PATH / "images")


if __name__ == "__main__":
    main()