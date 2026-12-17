import cv2
import georef

img = cv2.imread(r"C:\Users\ambri\Desktop\Master TELENVI\S3\PPro\support.jpeg")
cibles = georef.detect(img)

for t in cibles:
    print(t["id"], round(t["x"], 2), round(t["y"], 2), t["arcs"])

cv2.imwrite("detection.png", georef.draw(img, cibles))