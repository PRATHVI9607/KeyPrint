"""Real face gate for the receiver side (replaces the simulated vectors in face.py for demos).

Uses two small open models that ship with OpenCV's model zoo:
  * YuNet     - face detector with 5 landmarks      (models/face_detection_yunet_2023mar.onnx)
  * SFace     - 128-number face embedding            (models/face_recognition_sface_2021dec.onnx)
On the phone the PRD plans EdgeFace through LiteRT plus BiometricPrompt; the gate logic
(enrol once on the recipient's own device, compare at open, template never put in the video)
is the same.

Liveness here is a BASIC two-pose challenge: the person gives one picture looking straight and
one with the head turned. Both must be the enrolled person and the head angle must change.
A still photo held up to the camera fails it; a video of the person or a moving photo may not.
It is a demo-level check, not a certified anti-spoofing system.
"""
import os

import cv2
import numpy as np

MODELS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")
DET = os.path.join(MODELS, "face_detection_yunet_2023mar.onnx")
REC = os.path.join(MODELS, "face_recognition_sface_2021dec.onnx")
MATCH_THRESHOLD = 0.363   # SFace cosine threshold recommended by the model authors
TURN_DELTA = 0.12         # minimum change in head-turn ratio between the two liveness poses

_det = _rec = None


class FaceError(Exception):
    pass


def available():
    return os.path.exists(DET) and os.path.exists(REC)


def _models():
    global _det, _rec
    if _det is None:
        if not available():
            raise FaceError("face models missing: put the two .onnx files in the models/ folder")
        _det = cv2.FaceDetectorYN.create(DET, "", (320, 320), 0.8)
        _rec = cv2.FaceRecognizerSF.create(REC, "")
    return _det, _rec


def to_bgr(data):
    """Accept raw image bytes, a file path or a BGR array."""
    if isinstance(data, np.ndarray):
        return data
    if isinstance(data, (str, os.PathLike)):
        img = cv2.imread(str(data))
    else:
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise FaceError("could not read the image")
    return img


def analyse(image):
    """Return (embedding, head_turn, box, face_count). head_turn is about 0 looking straight,
    negative or positive when the head is turned."""
    det, rec = _models()
    img = to_bgr(image)
    h, w = img.shape[:2]
    scale = 640 / max(h, w) if max(h, w) > 640 else 1.0
    if scale != 1.0:
        img = cv2.resize(img, (int(w * scale), int(h * scale)))
        h, w = img.shape[:2]
    det.setInputSize((w, h))
    _, faces = det.detect(img)
    if faces is None or len(faces) == 0:
        raise FaceError("no face found")
    f = max(faces, key=lambda r: r[2] * r[3])
    emb = rec.feature(rec.alignCrop(img, f)).flatten().astype(np.float64)
    emb /= np.linalg.norm(emb)
    (rex, rey), (lex, ley), (nx, ny) = f[4:6], f[6:8], f[8:10]
    eye_mid, eye_dist = (rex + lex) / 2, max(1.0, abs(lex - rex))
    turn = float((nx - eye_mid) / eye_dist)
    return emb, turn, [float(x) for x in f[:4]], int(len(faces))


def embedding(image):
    return analyse(image)[0]


def similarity(a, b):
    return float(np.dot(a, b))


def liveness_check(enrolled, straight_img, turned_img):
    """Two-pose challenge. Returns (ok, details dict)."""
    e1, t1, _, n1 = analyse(straight_img)
    e2, t2, _, n2 = analyse(turned_img)
    s1, s2 = similarity(enrolled, e1), similarity(enrolled, e2)
    d = {"match_straight": round(s1, 3), "match_turned": round(s2, 3), "turn_straight": round(t1, 3),
         "turn_turned": round(t2, 3), "turn_change": round(abs(t2 - t1), 3), "faces_seen": max(n1, n2),
         "threshold": MATCH_THRESHOLD}
    d["same_person"] = s1 >= MATCH_THRESHOLD and s2 >= MATCH_THRESHOLD
    d["head_moved"] = abs(t2 - t1) >= TURN_DELTA
    d["single_face"] = max(n1, n2) == 1
    return d["same_person"] and d["head_moved"] and d["single_face"], d
