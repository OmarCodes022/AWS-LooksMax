import math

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
        return 60.0, "Canthal tilt data unavailable"

    tilt = (left_outer["Y"] - right_outer["Y"]) / bbox.get("Height", 1)
    # Neutral tilt (~0) scores 65; positive tilt scores up to 100
    score = clamp(65 + (tilt / 0.06) * 35)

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
        return 65.0, "Eye symmetry data unavailable"

    diff = abs(left_p["Y"] - right_p["Y"]) / bbox.get("Height", 1)
    # Wider tolerance: diff of 0.03 → ~85, diff of 0.07 → ~65
    score = clamp(100 - (diff / 0.20) * 100)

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
    ujl = lm.get("upperJawlineLeft")
    ujr = lm.get("upperJawlineRight")
    if not mjl or not mjr:
        return 60.0, "Jawline data unavailable"

    face_w = bbox.get("Width", 1)
    mid_ratio = (mjr["X"] - mjl["X"]) / face_w

    # Upper jawline (cheekbones) vs mid jawline gives a taper ratio:
    # a strong jaw has mid close to upper width; a weak jaw tapers sharply
    if ujl and ujr:
        upper_ratio = (ujr["X"] - ujl["X"]) / face_w
        taper = mid_ratio / upper_ratio if upper_ratio > 0 else 1.0
        # Ideal taper ~0.85 (jaw slightly narrower than cheeks)
        score = clamp(100 - abs(taper - 0.85) / 0.30 * 100)
    else:
        # Fallback: mid jaw width alone; realistic ideal ~0.65
        score = clamp(100 - abs(mid_ratio - 0.65) / 0.35 * 100)
        taper = mid_ratio

    if taper > 0.80:
        comment = "Strong jawline definition"
    elif taper > 0.65:
        comment = "Average jaw width"
    else:
        comment = "Narrow jawline detected"

    return round(score, 1), comment


def score_facial_symmetry(lm, bbox):
    # Use bbox center — more stable than nose X when face is slightly turned
    cx = bbox.get("Left", 0) + bbox.get("Width", 1) / 2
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
        return 65.0, "Facial symmetry data unavailable"

    avg = sum(diffs) / len(diffs)
    # Wider tolerance: avg of 0.03 → ~80, avg of 0.05 → ~67
    score = clamp(100 - (avg / 0.15) * 100)

    if avg < 0.01:
        comment = "Near-perfect facial symmetry"
    elif avg < 0.04:
        comment = "Good facial symmetry"
    else:
        comment = "Asymmetry detected"

    return round(score, 1), comment


def score_face_ratio(lm, bbox):
    brow_l = lm.get("leftEyeBrowUp")
    brow_r = lm.get("rightEyeBrowUp")
    nose   = lm.get("nose")
    chin   = lm.get("chinBottom")

    # Use noseLeft/noseRight Y as nose base (more accurate than nose tip for thirds)
    nose_l = lm.get("noseLeft")
    nose_r = lm.get("noseRight")
    nose_base = nose_l or nose_r or nose

    if brow_l and brow_r and nose_base and chin:
        brow_y      = (brow_l["Y"] + brow_r["Y"]) / 2
        nose_base_y = (nose_l["Y"] + nose_r["Y"]) / 2 if nose_l and nose_r else nose_base["Y"]
        mid_third   = nose_base_y - brow_y
        lower_third = chin["Y"]   - nose_base_y
        if mid_third <= 0:
            return 60.0, "Facial thirds data invalid"
        ratio = lower_third / mid_third
        # With nose base as separator, ideal balanced face gives ratio ~1.0
        ideal = 1.0
        diff  = abs(ratio - ideal)
        score = clamp(100 - (diff / 0.45) * 100)

        if diff < 0.12:
            comment = "Balanced facial thirds"
        elif ratio > ideal + 0.15:
            comment = "Long lower face"
        else:
            comment = "Short lower face"
    else:
        # Typical face W:H is ~0.68-0.75, not the golden ratio
        ratio  = bbox.get("Width", 1) / bbox.get("Height", 1)
        ideal  = 0.72
        diff   = abs(ratio - ideal)
        score  = clamp(100 - (diff / 0.20) * 100)
        comment = "Near-ideal face shape" if diff < 0.05 else "Face ratio off"

    return round(score, 1), comment


def score_interocular_distance(lm, bbox):
    left_p  = lm.get("leftPupil")  or lm.get("eyeLeft")
    right_p = lm.get("rightPupil") or lm.get("eyeRight")
    if not left_p or not right_p:
        return 65.0, "Interocular data unavailable"

    iod   = abs(right_p["X"] - left_p["X"])
    ratio = iod / bbox.get("Width", 1)
    ideal = 0.46
    diff  = abs(ratio - ideal)
    # Fixed denominator avoids over-penalising small deviations
    score = clamp(100 - (diff / 0.25) * 100)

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
