import sys
import scale

BASE = r"C:\Users\ambri\Desktop\Master TELENVI\S3\PPro"

sys.argv = [
    "scale.py",
    "--model", BASE + r"\Dense_14s\out_0_img\dense\sparse",
    "--images", BASE + r"\Dense_14s\out_0_img\dense\images",   # à vérifier
    "--reference", BASE + r"\support.jpeg",
    "--targets", BASE + r"\targets_ref.csv",                   # à créer
    "--out", "calage",
]
scale.main()