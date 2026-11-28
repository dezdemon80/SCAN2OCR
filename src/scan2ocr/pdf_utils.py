"""PDF -> PNG (pdftoppm) + deskew (OpenCV)."""
import os
import shutil
import subprocess
import tempfile

import cv2
import numpy as np

from . import config


def pdf_to_images(pdf_path, dpi=None, pages=None):
    """Split a PDF into PNG rasters with pdftoppm.

    Returns a list of paths to PNG files (one per page).
    """
    if dpi is None:
        dpi = config.DPI

    tmpdir = tempfile.mkdtemp(prefix="s2o_pdf2img_")
    try:
        # pdftoppm creates files named page-N.ext
        cmd = [
            "pdftoppm", "-png", "-r", str(dpi),
        ]
        if pages is not None:
            first, last = pages[0], pages[-1] + 1 if pages else None
            cmd += ["-f", str(first), "-l", str(last - 1) if last else str(first)]

        cmd += [pdf_path, os.path.join(tmpdir, "page")]

        subprocess.run(cmd, check=True, capture_output=True, text=True)

        images = sorted(
            os.path.join(tmpdir, f)
            for f in os.listdir(tmpdir)
            if f.startswith("page-") and f.endswith(".png")
        )
        return images, tmpdir
    except subprocess.CalledProcessError as exc:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise RuntimeError(f"pdftoppm failed: {exc.stderr}") from exc


def deskew(image_path):
    """Correct page skew with OpenCV.

    Returns a numpy array (BGR) with the aligned image.
    Uses the minimum enclosing rectangle of the detected contours.
    """
    img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise RuntimeError(f"Failed to read image: {image_path}")

    # Binarize for reliable contour detection
    _, thresh = cv2.threshold(img, 150, 255, cv2.THRESH_BINARY_INV)

    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # Collect all contour points (noise excluded)
    all_points = []
    for cnt in contours:
        if cv2.contourArea(cnt) > 500:  # noise filter
            all_points.append(cnt)

    if not all_points:
        return img  # no contours — return the image as is

    # Merge all points
    combined = np.vstack(all_points)

    # Find the minimum enclosing rectangle
    rect = cv2.minAreaRect(combined)
    center, size, angle = rect

    # minAreaRect returns an angle in the range [-90, 0) in OpenCV 4.x
    # Adjust it for the correct rotation
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle

    # Rotate the image
    h, w = img.shape
    M = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
    deskewed = cv2.warpAffine(
        img, M, (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )

    return deskewed


def save_deskewed(deskewed_img, output_path):
    """Save the aligned image as PNG."""
    success = cv2.imwrite(output_path, deskewed_img)
    if not success:
        raise RuntimeError(f"Failed to save image: {output_path}")
    return output_path
