import os
import scale as g

model = r"C:\Users\ambri\Desktop\Master TELENVI\S3\PPro\Dense_14s\out_0_img\dense\sparse"
cams = g.read_cameras_bin(os.path.join(model, "cameras.bin"))
imgs = g.read_images_bin(os.path.join(model, "images.bin"))