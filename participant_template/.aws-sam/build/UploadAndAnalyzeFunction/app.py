import json
import logging
import urllib.parse
import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# ── Hardcode these before distributing ───────────────────────────────────────
NAME      = "YOUR_NAME"                                              # TODO
TOPIC_ARN = "arn:aws:sns:eu-west-3:783772616861:looksmax-submit"
# ─────────────────────────────────────────────────────────────────────────────

s3          = boto3.client("s3", region_name="eu-west-3", endpoint_url="https://s3.eu-west-3.amazonaws.com")
rekognition = boto3.client("rekognition", region_name="eu-west-1")
sns         = boto3.client("sns", region_name="eu-west-3")


def handler(event, context):
    record = event["Records"][0]
    bucket = record["s3"]["bucket"]["name"]
    key    = urllib.parse.unquote_plus(record["s3"]["object"]["key"])
    logger.info(f"[TRIGGER] bucket={bucket} key={key}")

    logger.info("[S3] downloading image...")
    image_bytes = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    logger.info(f"[S3] downloaded {len(image_bytes)} bytes")

    logger.info("[REKOGNITION] detecting faces...")
    response = rekognition.detect_faces(Image={"Bytes": image_bytes}, Attributes=["ALL"])
    faces = response.get("FaceDetails", [])
    logger.info(f"[REKOGNITION] found {len(faces)} face(s)")

    if not faces:
        logger.warning("[REKOGNITION] no faces detected — aborting")
        return

    face = faces[0]
    confidence = round(face.get("Confidence", 0), 2)
    logger.info(f"[REKOGNITION] using face[0] confidence={confidence} landmarks={len(face.get('Landmarks', []))}")

    logger.info("[S3] generating presigned URL...")
    photo_url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": key},
        ExpiresIn=43200,
    )
    logger.info(f"[S3] presigned URL generated (expires 12h)")

    payload = {"name": NAME, "face": face, "photo_url": photo_url}
    logger.info(f"[SNS] publishing to {TOPIC_ARN}...")
    sns.publish(TopicArn=TOPIC_ARN, Message=json.dumps(payload, default=str))
    logger.info(f"[SNS] published — name={NAME}")
