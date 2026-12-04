"""
Objectif : géoréférencer le nuage de points
"""

#import des librairies
import os

import cv2
import matplotlib.pyplot as plt
import numpy as np
from keras.models import load_model

from opencvutility import (
    rotate_jpeg,
    morphology,
    extract_contours,
    check_concavity,
    extract_roi,
)

# Kernel for Morphological operations
kernel = np.ones((3, 3), np.uint8)

def detect_gcp(file_name):
    """
    This is the main function which uses other function from different modules
    to detect possible-gcps and output their probability in the image.

    :param str file_name: Path to image-file
    :return: List of co-ordinates of bounding-boxes and their probabilities
    """
    result = []

    # rotates jpeg
    rotate_jpeg(file_name)
    img = cv2.imread(file_name)

    # calculates image-intensity that could be used to set the threshold automatically
    # h, w, c = img.shape
    # avg = sum(np.ravel(img)) / (h * w * c)

    # Thresholds image in RGB-space and performs morphology on it
    thresh_rgb = _rgb_threshold(img, 180)
    thresh_rgb = morphology(thresh_rgb, kernel)

    # Thresholds image in DRGB-space and performs morphology on it
    thresh_Drgb = _drgb_threshold(img)
    thresh_Drgb = morphology(thresh_Drgb, kernel)

    # BITWISE and of the two binary images (RGB, DRGB)
    thresh = cv2.bitwise_and(thresh_rgb, thresh_Drgb)

    # Extracting valid contours after doing some checks, and drawing a bounding-box
    contours = extract_contours(thresh)
    contours1 = _check_contour_area(contours)
    contours2 = check_concavity(contours1)
    bboxs = _box_area(contours2, img)

    # Iterates over every bounding box and does verification at different stages
    rois = extract_roi(img, bboxs)
    for (roi, bbox) in zip(rois, bboxs):

        # Extracts differential data to calculate orientation
        xs, ys, dxs, dys, edges = _quiver_data(roi)
        orientations = _extract_angles(dxs, dys)

        # Generates a 9-bin histogram based on edge orientations after smoothening it
        bins = np.zeros((36, 1), np.uint)
        fig, ax = plt.subplots()
        data = ax.hist(orientations, 36, (0, 360))
        bins = np.transpose(bins)

        # Smoothing histogram-plot
        for i in range(36):
            if i == 0:
                bins[0][i] = data[0][i] + data[0][35] + data[0][i + 1]
            if i == 35:
                bins[0][i] = data[0][i - 1] + data[0][i] + data[0][0]
            else:
                bins[0][i] = data[0][i - 1] + data[0][i] + data[0][i + 1]

        # Peak Detection using impulses, that are almost 90-degree apart
        ans = np.zeros((1, 9), np.uint)
        for i in range(9):
            a = np.zeros((1, 36), np.uint)
            a[0][i] = 100
            a[0][9 + i] = 100
            a[0][18 + i] = 100
            a[0][27 + i] = 100
            ans[0][i] = sum(a[0] * bins[0])
        peak = int(np.argmax(ans[0]))
        stages = 0

        # Peak verification by looking at the local neighbourhood
        if (
            np.max(bins[0][max(peak - 2, 0) : peak + 2])
            >= np.max(bins[0][max(0, peak - 4) : peak + 4])
            >= 5
        ):
            stages = stages + 1

        if (
            np.max(bins[0][peak + 9 - 2 : peak + 9 + 2])
            >= np.max(bins[0][peak + 9 - 4 : peak + 9 + 4])
            >= 5
        ):
            stages = stages + 1

        if (
            np.max(bins[0][peak + 18 - 2 : peak + 18 + 2])
            >= np.max(bins[0][peak + 18 - 4 : peak + 18 + 4])
            >= 5
        ):
            stages = stages + 1

        if (
            np.max(bins[0][peak + 27 - 2 : min(peak + 27 + 2, 36)])
            >= np.max(bins[0][peak + 27 - 4 : min(peak + 27 + 4, 36)])
            >= 5
        ):
            stages = stages + 1

        # Probability of GCP-presence using trained-model
        edges = cv2.resize(edges, (28, 28))
        probability = classifier(edges)

        # Isometric weighting between the CV-algorithm and ML-model
        answer = 0.5 * stages / 4 + 0.5 * probability[0][0]

        # If the possible-GCP passes 3 or more stages in CV-algorithm
        # and has a probability of greater than  or equal to 0.75
        # and the total combined proability is greater than 0.875 than it is a GCP
        if stages / 4 >= 0.75 and probability[0][0] >= 0.75 and answer >= 0.875:
            result.append({"Co-ordinates": bbox, "Probability": answer})

        plt.close('all')

    return result