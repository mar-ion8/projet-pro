"""Reproduit l'API `pycolmap.panorama` (Matcher, Mapper, reconstruct...)
en s'appuyant sur le script d'exemple COLMAP enregistré sous panorama_sfm_v2.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import pycolmap
from pycolmap import logging

from panorama_sfm_v2 import PANO_RENDER_OPTIONS, render_perspective_images


class Matcher(Enum):
    SEQUENTIAL = "sequential"
    EXHAUSTIVE = "exhaustive"
    VOCABTREE = "vocabtree"
    SPATIAL = "spatial"


class Mapper(Enum):
    INCREMENTAL = "incremental"


class PanoRenderType(Enum):
    PERSPECTIVE_OVERLAPPING = "overlapping"
    PERSPECTIVE_NON_OVERLAPPING = "non-overlapping"


@dataclass
class PanoramaReconstructionOptions:
    matcher: Matcher = Matcher.SEQUENTIAL
    mapper: Mapper = Mapper.INCREMENTAL
    render_type: PanoRenderType = PanoRenderType.PERSPECTIVE_OVERLAPPING
    random_seed: int = 0
    num_threads: int = -1
    gpu_index: str = "-1"
    use_gpu: bool = True
    # Optionnel : chemin d'un arbre de vocabulaire COLMAP (.bin) pour activer
    # la détection de boucle en matching séquentiel. Vide = désactivée.
    vocab_tree_path: str = ""
    # Vérification géométrique avec contraintes du rig (voir plus bas).
    rig_verification: bool = False
    # Nombre de threads du matching seul (None = même valeur que num_threads).
    # Mettre 1 si l'erreur "already exists" persiste.
    match_num_threads: int | None = None


def _set(obj, name: str, value) -> None:
    """Affecte un attribut seulement s'il existe dans cette version de pycolmap."""
    if hasattr(obj, name):
        setattr(obj, name, value)


def reconstruct(
    input_image_path: Path,
    output_path: Path,
    options: PanoramaReconstructionOptions | None = None,
):
    """Lance le SfM sur des panoramas 360° équirectangulaires.

    Sortie dans output_path :
      images/      vues en perspective rendues
      masks/       masques utilisés pour l'extraction de features
      database.db
      sparse/0/    modèle épars
    """
    options = options or PanoramaReconstructionOptions()
    input_image_path = Path(input_image_path)
    output_path = Path(output_path)

    if options.mapper != Mapper.INCREMENTAL:
        raise NotImplementedError("Seul Mapper.INCREMENTAL est géré.")
    if options.use_gpu and not pycolmap.has_cuda:
        raise RuntimeError("pycolmap sans CUDA : installe la wheel +cuda")

    device = pycolmap.Device.cuda if options.use_gpu else pycolmap.Device.cpu
    pycolmap.set_random_seed(options.random_seed)

    # Chemins
    image_dir = output_path / "images"
    mask_dir = output_path / "masks"
    image_dir.mkdir(exist_ok=True, parents=True)
    mask_dir.mkdir(exist_ok=True, parents=True)

    database_path = output_path / "database.db"
    if database_path.exists():
        database_path.unlink()

    rec_path = output_path / "sparse"
    rec_path.mkdir(exist_ok=True, parents=True)

    # Panoramas d'entrée
    pano_image_names = sorted(
        p.relative_to(input_image_path).as_posix()
        for p in input_image_path.rglob("*")
        if not p.is_dir()
    )
    logging.info(f"Found {len(pano_image_names)} images in {input_image_path}.")

    # 1. Rendu des vues en perspective + rig
    rig_config = render_perspective_images(
        pano_image_names,
        input_image_path,
        image_dir,
        mask_dir,
        PANO_RENDER_OPTIONS[options.render_type.value],
    )

    # 2. Extraction des features (GPU si demandé)
    extraction_options = pycolmap.FeatureExtractionOptions()
    _set(extraction_options, "num_threads", options.num_threads)
    _set(extraction_options, "gpu_index", options.gpu_index)
    pycolmap.extract_features(
        database_path,
        image_dir,
        reader_options={"mask_path": mask_dir},
        camera_mode=pycolmap.CameraMode.PER_FOLDER,
        extraction_options=extraction_options,
        device=device,
    )

    with pycolmap.Database.open(database_path) as db:
        pycolmap.apply_rig_config([rig_config], db)

    # 3. Matching
    matching_options = pycolmap.FeatureMatchingOptions()
    # La vérification géométrique avec contraintes de rig provoque l'erreur
    # "Two view geometry ... already exists" sur ce build : désactivée par défaut.
    matching_options.rig_verification = options.rig_verification
    matching_options.skip_image_pairs_in_same_frame = True
    match_threads = (
        options.match_num_threads
        if options.match_num_threads is not None
        else options.num_threads
    )
    _set(matching_options, "num_threads", match_threads)
    _set(matching_options, "gpu_index", options.gpu_index)

    if options.matcher == Matcher.SEQUENTIAL:
        # La détection de boucle exige un fichier d'arbre de vocabulaire.
        # Sans chemin fourni, on la désactive (sinon COLMAP plante).
        use_loop = bool(options.vocab_tree_path)
        pairing_options = pycolmap.SequentialPairingOptions(
            loop_detection=use_loop
        )
        if use_loop:
            _set(pairing_options, "vocab_tree_path", str(options.vocab_tree_path))
        pycolmap.match_sequential(
            database_path,
            pairing_options=pairing_options,
            matching_options=matching_options,
            device=device,
        )
    elif options.matcher == Matcher.EXHAUSTIVE:
        pycolmap.match_exhaustive(
            database_path, matching_options=matching_options, device=device
        )
    elif options.matcher == Matcher.VOCABTREE:
        pycolmap.match_vocabtree(
            database_path, matching_options=matching_options, device=device
        )
    elif options.matcher == Matcher.SPATIAL:
        pycolmap.match_spatial(
            database_path, matching_options=matching_options, device=device
        )

    # 4. Reconstruction incrémentale
    mapper_options = pycolmap.IncrementalPipelineOptions(
        ba_refine_sensor_from_rig=False,
        ba_refine_focal_length=False,
        ba_refine_principal_point=False,
        ba_refine_extra_params=False,
    )
    _set(mapper_options, "num_threads", options.num_threads)

    recs = pycolmap.incremental_mapping(
        database_path, image_dir, rec_path, mapper_options
    )
    for idx, rec in recs.items():
        logging.info(f"#{idx} {rec.summary()}")
    return recs
