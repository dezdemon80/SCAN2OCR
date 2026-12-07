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
            config.PDFTOPPM, "-png", "-r", str(dpi),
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


# Longest side of the thumbnail the skew estimator scores its candidate angles
# on: enough detail to resolve text lines at 300 dpi, small enough that the
# whole search stays far below a second per page.
_SCORE_MAX_DIM = 800


def _binarize(gray):
    """Return the ink mask of a grayscale page.

    Args:
        gray: single-channel numpy array of the page.

    Returns:
        numpy array — the same shape, ink pixels as 255 and background as 0.
    """
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return binary


def _shrink(binary, max_dim=_SCORE_MAX_DIM):
    """Shrink an ink mask so that its longest side is at most ``max_dim``.

    Args:
        binary: single-channel ink mask.
        max_dim: longest side of the result, in pixels.

    Returns:
        numpy array — the mask, unchanged if it already fits.
    """
    h, w = binary.shape
    scale = max_dim / max(h, w)
    if scale >= 1.0:
        return binary
    size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
    return cv2.resize(binary, size, interpolation=cv2.INTER_AREA)


def _rotate(binary, angle):
    """Rotate an ink mask around its centre, keeping the canvas size.

    Args:
        binary: single-channel ink mask.
        angle: counter-clockwise rotation in degrees (OpenCV convention).

    Returns:
        numpy array — the rotated mask with the original width and height.
    """
    h, w = binary.shape
    matrix = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    return cv2.warpAffine(binary, matrix, (w, h),
                          flags=cv2.INTER_NEAREST,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def _profile_variance(binary):
    """Score an ink mask by the variance of its row-wise ink sums.

    Text lines are horizontal on a straight page, so the per-row ink counts
    alternate between dense and empty rows and the variance is maximal.

    Args:
        binary: single-channel ink mask.

    Returns:
        float — variance of the row sums (0.0 for a page without ink).
    """
    rows = binary.sum(axis=1, dtype=np.float64)
    return float(rows.var())


def estimate_skew_angle(image):
    """Estimate the correction angle of a page by text-line horizontality.

    The projection-variance method: the page is binarized, downscaled for
    scoring and rotated through the candidate angles of
    ``[-DESKEW_MAX_DEGREES, +DESKEW_MAX_DEGREES]`` in steps of
    ``DESKEW_STEP_DEGREES``. The angle whose row-wise ink profile has the
    highest variance aligns the text lines, so it is the angle to rotate the
    page by. A page that is already straight scores best at 0 degrees.

    Args:
        image: single-channel numpy array of the page (not a path).

    Returns:
        float — the correction angle in degrees, positive being counter-clockwise.

        None — when the page has no ink or the profile stays flat, i.e. the
        measurement is inconclusive and the page must not be rotated.
    """
    if image is None or image.ndim != 2:
        return None

    if image.min() == image.max():
        # A perfectly flat page carries no text lines to measure.
        return None

    binary = _shrink(_binarize(image))
    if not binary.any():
        return None

    step = config.DESKEW_STEP_DEGREES
    limit = config.DESKEW_MAX_DEGREES
    if step <= 0:
        step = 0.5

    count = int(round(2 * limit / step))
    best_angle, best_score = None, -1.0
    baseline_angle, baseline_score = None, None
    for idx in range(count + 1):
        angle = round(-limit + idx * step, 6)
        score = _profile_variance(_rotate(binary, angle))
        if baseline_score is None or abs(angle) < abs(baseline_angle) - 1e-9:
            # The candidate closest to zero degrees: the reference profile of
            # the page as it stands.
            baseline_angle, baseline_score = angle, score
        if score > best_score:
            best_angle, best_score = angle, score

    if best_score <= 0.0 or baseline_score is None:
        return None
    if abs(best_angle) > 1e-9 and best_score <= baseline_score * 1.02:
        # The profile is flat: no candidate angle lines the text up any better
        # than the page already does, so the measurement is not trustworthy.
        return None
    return best_angle


def deskew(image_path):
    """Correct page skew with OpenCV.

    The skew is measured from the horizontality of text lines (see
    ``estimate_skew_angle``), not from the enclosing rectangle of the ink.
    A page whose measured skew is below ``config.DESKEW_MIN_DEGREES`` is
    returned as the original array: no ``warpAffine`` runs at all, so the
    resampling never smears the thin borders that table detection relies on.

    Args:
        image_path: path of the page PNG produced by ``pdf_to_images``.

    Returns:
        numpy array — the grayscale page, rotated by at most
        ``config.DESKEW_MAX_DEGREES`` degrees on the unchanged canvas
        (``cv2.BORDER_REPLICATE``), or the untouched page when the estimate is
        small or inconclusive.

    Raises:
        RuntimeError: if the file cannot be read.
    """
    img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise RuntimeError(f"Failed to read image: {image_path}")

    angle = estimate_skew_angle(img)
    if angle is None or abs(angle) < config.DESKEW_MIN_DEGREES:
        return img  # straight or inconclusive — never resample

    # Clamp the correction to the configured maximum.
    limit = config.DESKEW_MAX_DEGREES
    angle = max(-limit, min(limit, angle))

    # Rotate the image
    h, w = img.shape
    matrix = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    deskewed = cv2.warpAffine(
        img, matrix, (w, h),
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
