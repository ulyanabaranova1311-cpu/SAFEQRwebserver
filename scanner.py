"""Распознавание QR-кодов с помощью OpenCV."""
import cv2
import numpy as np


def read_image(path: str):
    """Читает файл (в том числе с кириллицей в пути)."""
    data = np.fromfile(path, dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def decode_image(img) -> str:
    """Возвращает текст QR-кода или пустую строку."""
    det = cv2.QRCodeDetector()
    text, _, _ = det.detectAndDecode(img)
    if text:
        return text
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    for scale in (1.5, 0.5, 2.0):
        resized = cv2.resize(gray, None, fx=scale, fy=scale)
        text, _, _ = det.detectAndDecode(resized)
        if text:
            return text
    return ""
