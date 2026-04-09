import json
import logging
import math
import uuid
import os
from datetime import datetime, timezone
from decimal import Decimal
import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])

WEIGHTS = {
    "canthal_tilt":          0.20,
    "eye_symmetry":          0.15,
    "jawline_definition":    0.20,
    "facial_symmetry":       0.20,
    "face_ratio":            0.10,
    "interocular_distance":  0.15,
}

TIERS = [
    (90, "Godtier"),
    (75, "Chad"),
    (60, "Decent"),
    (45, "Average"),
    (0,  "Struggle"),
]


def correct_for_roll(face):
    roll = face.get("Pose", {}).get("Roll", 0)
    bbox = face.get("BoundingBox", {})
    cx = bbox.get("Left", 0) + bbox.get("Width", 1) / 2
    cy = bbox.get("Top", 0) + bbox.get("Height", 1) / 2
    angle = -math.radians(roll)
    cos_a, sin_a = math.cos(angle), math.sin(angle)

    corrected = []
    for lm in face.get("Landmarks", []):
        dx, dy = lm["X"] - cx, lm["Y"] - cy
        corrected.append({
            "Type": lm["Type"],
            "X": cx + dx * cos_a - dy * sin_a,
            "Y": cy + dx * sin_a + dy * cos_a,
        })

    if not corrected:
        return face, bbox

    xs = [lm["X"] for lm in corrected]
    ys = [lm["Y"] for lm in corrected]
    corrected_bbox = {
        "Left":   min(xs),
        "Top":    min(ys),
        "Width":  max(xs) - min(xs),
        "Height": max(ys) - min(ys),
    }

    corrected_face = dict(face)
    corrected_face["Landmarks"] = corrected
    return corrected_face, corrected_bbox


def get_landmarks(face):
    return {lm["Type"]: lm for lm in face.get("Landmarks", [])}


def clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, v))


def score_canthal_tilt(lm, bbox):
    left_outer  = lm.get("leftEyeLeft")  or lm.get("eyeLeft")
    right_outer = lm.get("rightEyeRight") or lm.get("eyeRight")
    if not left_outer or not right_outer:
        return 50.0, "Canthal tilt data unavailable"

    tilt = (left_outer["Y"] - right_outer["Y"]) / bbox.get("Height", 1)
    score = clamp(50 + (tilt / 0.08) * 50)

    if tilt > 0.02:
        comment = "Hunter eyes detected"
    elif tilt > -0.02:
        comment = "Neutral canthal tilt"
    else:
        comment = "Negative canthal tilt"

    return round(score, 1), comment


def score_eye_symmetry(lm, bbox):
    left_p  = lm.get("leftPupil")  or lm.get("eyeLeft")
    right_p = lm.get("rightPupil") or lm.get("eyeRight")
    if not left_p or not right_p:
        return 50.0, "Eye symmetry data unavailable"

    diff = abs(left_p["Y"] - right_p["Y"]) / bbox.get("Height", 1)
    score = clamp(100 - (diff / 0.12) * 100)

    if diff < 0.03:
        comment = "Eyes perfectly level"
    elif diff < 0.07:
        comment = "Minor eye asymmetry"
    else:
        comment = "Noticeable eye asymmetry"

    return round(score, 1), comment


def score_jawline_definition(lm, bbox):
    mjl = lm.get("midJawlineLeft")
    mjr = lm.get("midJawlineRight")
    if not mjl or not mjr:
        return 50.0, "Jawline data unavailable"

    jaw_w  = mjr["X"] - mjl["X"]
    face_w = bbox.get("Width", 1)
    ratio  = jaw_w / face_w

    score = clamp(100 - abs(ratio - 0.80) / 0.20 * 100)

    if ratio > 0.75:
        comment = "Strong jawline definition"
    elif ratio > 0.55:
        comment = "Average jaw width"
    else:
        comment = "Narrow jawline detected"

    return round(score, 1), comment


def score_facial_symmetry(lm, bbox):
    nose = lm.get("nose")
    cx = nose["X"] if nose else bbox.get("Left", 0) + bbox.get("Width", 1) / 2
    fw = bbox.get("Width", 1)

    pairs = [
        ("leftEyeBrowLeft",  "rightEyeBrowRight"),
        ("leftEyeBrowRight", "rightEyeBrowLeft"),
        ("leftEyeLeft",      "rightEyeRight"),
        ("leftEyeRight",     "rightEyeLeft"),
        ("midJawlineLeft",   "midJawlineRight"),
    ]

    diffs = []
    for lk, rk in pairs:
        l, r = lm.get(lk), lm.get(rk)
        if l and r:
            diffs.append(abs(abs(l["X"] - cx) / fw - abs(r["X"] - cx) / fw))

    if not diffs:
        return 50.0, "Facial symmetry data unavailable"

    avg = sum(diffs) / len(diffs)
    score = clamp(100 - (avg / 0.10) * 100)

    if avg < 0.01:
        comment = "Near-perfect facial symmetry"
    elif avg < 0.03:
        comment = "Good facial symmetry"
    else:
        comment = "Asymmetry detected"

    return round(score, 1), comment


def score_face_ratio(lm, bbox):
    brow_l = lm.get("leftEyeBrowUp")
    brow_r = lm.get("rightEyeBrowUp")
    nose   = lm.get("nose")
    chin   = lm.get("chinBottom")

    if brow_l and brow_r and nose and chin:
        brow_y      = (brow_l["Y"] + brow_r["Y"]) / 2
        mid_third   = nose["Y"]  - brow_y
        lower_third = chin["Y"]  - nose["Y"]
        if mid_third <= 0:
            return 50.0, "Facial thirds data invalid"
        ratio = lower_third / mid_third
        ideal = 1.0
        diff  = abs(ratio - ideal)
        score = clamp(100 - (diff / 0.35) * 100)

        if diff < 0.10:
            comment = "Balanced facial thirds"
        elif ratio > ideal + 0.15:
            comment = "Long lower face"
        else:
            comment = "Short lower face"
    else:
        ratio  = bbox.get("Width", 1) / bbox.get("Height", 1)
        golden = 0.618
        diff   = abs(ratio - golden)
        score  = clamp(100 - (diff / golden) * 100)
        comment = "Near-golden proportions" if diff < 0.05 else "Face ratio off"

    return round(score, 1), comment


def score_interocular_distance(lm, bbox):
    left_p  = lm.get("leftPupil")  or lm.get("eyeLeft")
    right_p = lm.get("rightPupil") or lm.get("eyeRight")
    if not left_p or not right_p:
        return 50.0, "Interocular data unavailable"

    iod   = abs(right_p["X"] - left_p["X"])
    ratio = iod / bbox.get("Width", 1)
    ideal = 0.46
    diff  = abs(ratio - ideal)
    score = clamp(100 - (diff / ideal) * 100)

    if diff < 0.05:
        comment = "Ideal eye spacing"
    elif ratio > ideal + 0.05:
        comment = "Wide-set eyes"
    else:
        comment = "Close-set eyes"

    return round(score, 1), comment


def compute_looksmax(face):
    face, bbox = correct_for_roll(face)
    lm = get_landmarks(face)

    raw = {
        "canthal_tilt":         score_canthal_tilt(lm, bbox),
        "eye_symmetry":         score_eye_symmetry(lm, bbox),
        "jawline_definition":   score_jawline_definition(lm, bbox),
        "facial_symmetry":      score_facial_symmetry(lm, bbox),
        "face_ratio":           score_face_ratio(lm, bbox),
        "interocular_distance": score_interocular_distance(lm, bbox),
    }

    metrics = {k: {"score": v[0], "comment": v[1]} for k, v in raw.items()}
    total   = round(sum(WEIGHTS[k] * metrics[k]["score"] for k in WEIGHTS), 1)
    tier    = next(label for threshold, label in TIERS if total >= threshold)

    return {
        "total_score": total,
        "tier":        tier,
        "metrics":     metrics,
    }


def floats_to_decimal(obj):
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: floats_to_decimal(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [floats_to_decimal(v) for v in obj]
    return obj


def process(name, face, photo_url=""):
    logger.info(f"[PROCESS] name={name} has_photo={'yes' if photo_url else 'no'} landmarks={len(face.get('Landmarks', []))}")

    looksmax = compute_looksmax(face)
    logger.info(f"[LOOKSMAX] name={name} score={looksmax['total_score']} tier={looksmax['tier']}")
    for metric, val in looksmax["metrics"].items():
        logger.info(f"  {metric}: {val['score']} — {val['comment']}")

    emotions = face.get("Emotions", [])
    dominant_emotion = max(emotions, key=lambda e: e["Confidence"]) if emotions else {}

    record = {
        "id":        str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "name":      name,
        "photo_url": photo_url,
        "looksmax":  looksmax,
        "dominant_emotion": {
            "type":       dominant_emotion.get("Type"),
            "confidence": round(float(dominant_emotion.get("Confidence", 0)), 2),
        },
        "age_range": face.get("AgeRange", {}),
        "smile": {
            "value":      face.get("Smile", {}).get("Value"),
            "confidence": round(float(face.get("Smile", {}).get("Confidence", 0)), 2),
        },
    }

    logger.info(f"[DYNAMODB] writing record id={record['id']}...")
    table.put_item(Item=floats_to_decimal(record))
    logger.info(f"[DYNAMODB] stored — name={name} score={looksmax['total_score']} tier={looksmax['tier']}")


def handler(event, _context):
    logger.info(f"[HANDLER] received {len(event['Records'])} SNS record(s)")
    for i, record in enumerate(event["Records"]):
        try:
            logger.info(f"[HANDLER] processing record {i+1}...")
            body = json.loads(record["Sns"]["Message"])
            name = body.get("name")
            face = body.get("face")
            photo_url = body.get("photo_url", "")

            logger.info(f"[HANDLER] name={name!r} has_face={face is not None} has_photo={bool(photo_url)}")

            if not name or not face:
                logger.warning(f"[HANDLER] skipping — missing name or face")
                continue

            process(name, face, photo_url)

        except Exception as e:
            logger.exception(f"[HANDLER] failed on record {i+1}: {e}")
            raise
