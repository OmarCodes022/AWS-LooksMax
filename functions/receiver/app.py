import json
import logging
import re
import uuid
import os
from datetime import datetime, timezone
from decimal import Decimal
import boto3

from looksmax import compute_looksmax

logger = logging.getLogger()
logger.setLevel(logging.INFO)

table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def floats_to_decimal(obj):
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: floats_to_decimal(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [floats_to_decimal(v) for v in obj]
    return obj


def process(name, face, photo_url="", photo_bucket="", photo_key=""):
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
        "photo_url":    photo_url,
        "photo_bucket": photo_bucket,
        "photo_key":    photo_key,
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
            photo_url    = body.get("photo_url", "")
            photo_bucket = body.get("photo_bucket", "")
            photo_key    = body.get("photo_key", "")

            # Fallback: parse bucket/key from presigned URL if participant
            # hasn't redeployed their template yet
            if photo_url and not photo_bucket:
                m = re.match(r"https://([^.]+)\.s3\.[^.]+\.amazonaws\.com/(.+?)(\?|$)", photo_url)
                if not m:
                    m = re.match(r"https://s3\.[^.]+\.amazonaws\.com/([^/]+)/(.+?)(\?|$)", photo_url)
                if m:
                    photo_bucket = m.group(1)
                    photo_key    = m.group(2)

            logger.info(f"[HANDLER] name={name!r} has_face={face is not None} has_photo={bool(photo_url)}")

            if not name or not face:
                logger.warning(f"[HANDLER] skipping — missing name or face")
                continue

            process(name, face, photo_url, photo_bucket, photo_key)

        except Exception as e:
            logger.exception(f"[HANDLER] failed on record {i+1}: {e}")
            raise
