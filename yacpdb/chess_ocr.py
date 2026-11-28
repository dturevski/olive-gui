"""In-memory diagram recognition using Fenshot's pretrained tile classifier.

Contour detection and preprocessing adapted from FENgine (MIT, Shreyash
Meshram, 2025). See ocr_models/LICENSE.FENgine.
Grid detection follows the signed-gradient/regular-boundary approach described
by Fenshot and Elucidation/tensorflow_chessbot; model provenance is in ocr_models/.
"""
import io
import threading
from pathlib import Path

MAX_BYTES = 1024 * 1024
MAX_PIXELS = 16_000_000
_lock = threading.Lock()
_model = None
# Fenshot's documented output order; no legality corrections or rotation.
PIECES = (None, 'K', 'Q', 'R', 'B', 'N', 'P', 'k', 'q', 'r', 'b', 'n', 'p')


class RecognitionError(ValueError):
    """Recognition failure with a stable code for translation by consumers."""

    messages = {
        'not_found': 'Could not find a chess board. Try cropping closer to the diagram.',
        'size': 'Paste an image no larger than 1 MB.',
        'dimensions': 'Image dimensions are too large.',
        'small': 'The diagram is too small to recognize.',
        'unreadable': 'Could not read this image. Paste a PNG or JPEG screenshot.',
        'result': 'The recognition model returned an unsupported result.',
        'confidence': 'Could not recognize the pieces confidently. Try a clearer diagram.',
    }

    def __init__(self, code):
        self.code = code
        super().__init__(self.messages[code])


def grid_candidates(gray):
    """Find seven regularly spaced internal boundaries, including frameless boards."""
    import cv2
    import numpy as np

    def sequences(response):
        local_max = cv2.dilate(response.reshape(1, -1), np.ones((1, 5), np.uint8)).ravel()
        peaks = np.flatnonzero((response >= local_max) & (response > response.max() * .2))
        # Bound work on dense text or noisy images.
        peaks = np.sort(peaks[np.argsort(response[peaks])[-80:]])
        found = {}
        for index, start in enumerate(peaks):
            for last in peaks[index + 1:]:
                step = (last - start) / 6
                if step < 8 or step * 8 > max(gray.shape) * 1.1:
                    continue
                positions = start + np.arange(7) * step
                distances = abs(positions[:, None] - peaks[None, :])
                closest = peaks[distances.argmin(axis=1)]
                if np.max(abs(positions - closest)) > max(2, step * .05):
                    continue
                spacing, origin = np.polyfit(np.arange(7), closest, 1)
                low, high = round(origin - spacing), round(origin + 7 * spacing)
                found[(low, high)] = float(response[closest].sum())
        return sorted(found, key=found.get, reverse=True)[:12]

    dy, dx = np.gradient(gray.astype(np.float32))
    xs = sequences(np.sqrt(np.maximum(dx, 0).sum(axis=0) * np.maximum(-dx, 0).sum(axis=0)))
    ys = sequences(np.sqrt(np.maximum(dy, 0).sum(axis=1) * np.maximum(-dy, 0).sum(axis=1)))
    for x0, x1 in xs:
        for y0, y1 in ys:
            if min(x1-x0, y1-y0) / max(x1-x0, y1-y0) < .93:
                continue
            if x0 < -2 or y0 < -2 or x1 > gray.shape[1]+2 or y1 > gray.shape[0]+2:
                continue
            yield np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], np.float32)


def detect_board(image):
    import cv2
    import numpy as np

    height, width = image.shape[:2]
    scale = min(1, 1000 / max(height, width))
    small = cv2.resize(image, (round(width * scale), round(height * scale)))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    masks = [cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                  cv2.THRESH_BINARY_INV, 11, 2),
             cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1],
             cv2.Canny(blur, 50, 150)]
    candidates = []
    for mask in masks:
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < max(1600, small.shape[0] * small.shape[1] * .04):
                continue
            approx = cv2.approxPolyDP(contour, .02 * cv2.arcLength(contour, True), True)
            if len(approx) != 4 or not cv2.isContourConvex(approx):
                continue
            points = approx.reshape(4, 2).astype(np.float32)
            sums, differences = points.sum(axis=1), np.diff(points, axis=1).ravel()
            ordered = points[[sums.argmin(), differences.argmin(), sums.argmax(), differences.argmax()]]
            sides = np.linalg.norm(ordered - np.roll(ordered, 1, axis=0), axis=1)
            if min(sides) / max(sides) < .8:
                continue
            candidates.append(ordered / scale)
    candidates.extend(points / scale for points in grid_candidates(gray))
    if min(height, width) / max(height, width) >= .97:
        candidates.append(np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32))
    best, best_score = None, 6
    target = np.array([[0, 0], [512, 0], [512, 512], [0, 512]], np.float32)
    parity = np.indices((8, 8)).sum(axis=0) % 2
    for points in candidates:
        transform = cv2.getPerspectiveTransform(points, target)
        preview = cv2.warpPerspective(image, transform * np.array([[.125], [.125], [1]]), (64, 64))
        means = cv2.cvtColor(preview, cv2.COLOR_BGR2GRAY).reshape(8, 8, 8, 8).mean(axis=(1, 3))
        score = float(means[parity == 0].mean() - means[parity == 1].mean())
        if score > best_score:
            best, best_score = transform, score
    if best is not None:
        return cv2.warpPerspective(image, best, (512, 512))
    raise RecognitionError('not_found')


def labels_to_fen(labels):
    rows = []
    for row in labels:
        result, empty = '', 0
        for label in row:
            piece = PIECES[int(label)]
            if piece is None:
                empty += 1
            else:
                result += (str(empty) if empty else '') + piece
                empty = 0
        rows.append(result + (str(empty) if empty else ''))
    return '/'.join(rows)


def recognize(contents):
    global _model
    if not contents or len(contents) > MAX_BYTES:
        raise RecognitionError('size')
    from PIL import Image, UnidentifiedImageError
    import cv2
    import numpy as np

    try:
        with Image.open(io.BytesIO(contents)) as source:
            if source.width * source.height > MAX_PIXELS:
                raise RecognitionError('dimensions')
            if min(source.size) < 64:
                raise RecognitionError('small')
            rgba = source.convert('RGBA')
            background = Image.new('RGBA', rgba.size, 'white')
            background.alpha_composite(rgba)
            image = cv2.cvtColor(np.array(background.convert('RGB')), cv2.COLOR_RGB2BGR)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise RecognitionError('unreadable') from exc
    board = detect_board(image)
    gray = cv2.resize(cv2.cvtColor(board, cv2.COLOR_BGR2GRAY), (256, 256))
    square_means = gray.reshape(8, 32, 8, 32).mean(axis=(1, 3))
    parity = np.indices((8, 8)).sum(axis=0) % 2
    if abs(float(square_means[parity == 0].mean() - square_means[parity == 1].mean())) < 6:
        raise RecognitionError('not_found')
    cells = np.stack([gray[r*32:(r+1)*32, c*32:(c+1)*32]
                      for r in range(8) for c in range(8)])
    cells = cells.astype(np.float32).reshape(64, 1024) / 255
    # One model per worker, initialized on first OCR request. Serialize inference
    # and initialization so concurrent requests cannot multiply model instances.
    with _lock:
        if _model is None:
            model_path = Path(__file__).resolve().parent / 'ocr_models/chess-tiles-v2.onnx'
            _model = cv2.dnn.readNetFromONNX(str(model_path))
        _model.setInput(cells)
        predictions = _model.forward()
    if predictions.shape != (64, 13) or not np.isfinite(predictions).all():
        raise RecognitionError('result')
    confidence = predictions.max(axis=1)
    if float(confidence.mean()) < .8 or float(confidence.min()) < .25:
        raise RecognitionError('confidence')
    return [labels_to_fen(predictions.argmax(axis=1).reshape(8, 8))]
