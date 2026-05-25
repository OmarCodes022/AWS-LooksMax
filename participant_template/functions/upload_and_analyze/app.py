import json
import urllib.parse
import boto3

# ── Fill in your details before deploying ────────────────────────────────────
NAME      = "YOUR_NAME"                                              # TODO
TOPIC_ARN = "arn:aws:sns:eu-west-3:783772616861:looksmax-submit"
# ─────────────────────────────────────────────────────────────────────────────

s3          = boto3.client("s3", region_name="eu-west-3", endpoint_url="https://s3.eu-west-3.amazonaws.com")
rekognition = boto3.client("rekognition", region_name="eu-west-1")
sns         = boto3.client("sns", region_name="eu-west-3")


def handler(event, context):
    # Step 1: Get the photo that was just uploaded to S3
    record = event["Records"][0]
    bucket = record["s3"]["bucket"]["name"]
    key    = urllib.parse.unquote_plus(record["s3"]["object"]["key"])
    image_bytes = s3.get_object(Bucket=bucket, Key=key)["Body"].read()

    # Step 2: Run Rekognition face detection
    response = rekognition.detect_faces(
        Image={"Bytes": image_bytes},
        Attributes=["ALL"],  # ALL gives us landmarks, emotions, age, smile, etc.
    )
    faces = response.get("FaceDetails", [])

    if not faces:
        print("No faces detected in image")
        return

    # Step 3: Generate a presigned URL so the leaderboard wall can display the photo
    # (we can't send image bytes through SNS — 256KB limit — so we send a URL instead)
    photo_url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": key},
        ExpiresIn=43200,  # 12 hours
    )

    # Step 4: Publish name + face data + photo URL to the workshop SNS topic.
    # The host's ReceiverFunction picks this up, runs the looksmax algorithm,
    # and stores the result in DynamoDB for the leaderboard.
    sns.publish(
        TopicArn=TOPIC_ARN,
        Message=json.dumps({
            "name":        NAME,
            "face":        faces[0],
            "photo_url":   photo_url,
            "photo_bucket": bucket,
            "photo_key":   key,
        }, default=str),
    )

    print(f"Submitted {NAME} — {len(faces[0].get('Landmarks', []))} landmarks detected")
