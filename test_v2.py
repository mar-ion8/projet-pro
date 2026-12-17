from pathlib import Path
import pycolmap

OUTPUT_PATH = Path(r"C:\Users\ambri\Desktop\Master TELENVI\S3\PPro\projet_pro_telenvi_donnees\out_0_img")
INPUT_IMAGE_PATH = Path(r"C:\Users\ambri\Desktop\Master TELENVI\S3\PPro\projet_pro_telenvi_donnees\0_img")

# 1. Tous les modèles éparses et leur taille
for m in sorted((OUTPUT_PATH / "sparse").iterdir()):
    r = pycolmap.Reconstruction(m)
    print(m.name, "->", r.num_reg_images(), "images recalées")

# 2. Noms d'images dans le modèle vs fichiers existants
rec = pycolmap.Reconstruction(OUTPUT_PATH / "sparse" / "0")
names = [im.name for im in rec.images.values()]
print("exemples de noms dans le modèle :", names[:3])

# où se trouvent réellement ces fichiers ?
for candidate in [INPUT_IMAGE_PATH, OUTPUT_PATH, OUTPUT_PATH / "images"]:
    ok = sum((candidate / n).exists() for n in names)
    print(f"{candidate} -> {ok}/{len(names)} trouvées")