# AWS Looksmax

A serverless workshop where participants upload a selfie and AWS scores their face live on a leaderboard.

Built with S3, Lambda, Rekognition, SNS, DynamoDB, and API Gateway.

---

## Architecture

![Architecture diagram](frontend/image.png)

Two stacks work together: a **host stack** (deployed once by the organizer) and a **participant stack** (each attendee deploys their own copy).

---

## How it works

### Participant flow

1. Participant deploys `participant_template/` -- creates a personal S3 bucket and a Lambda
2. Participant uploads their photo to their S3 bucket via the AWS console or CLI
3. S3 triggers `UploadAndAnalyzeFunction`, which:
   - Reads the image from S3
   - Calls **Amazon Rekognition** `DetectFaces` to extract facial landmarks, emotions, age range, and smile confidence
   - Generates a presigned S3 URL for the photo (12 hr expiry)
   - Publishes name + face data + photo URL to the host's shared **SNS topic**

### Host flow

1. SNS triggers `ReceiverFunction`, which runs the looksmax algorithm:
   - Corrects landmarks for head roll
   - Scores 6 facial metrics with weighted averaging:

   | Metric | Weight |
   |--------|--------|
   | Canthal Tilt | 20% |
   | Jawline Definition | 20% |
   | Facial Symmetry | 20% |
   | Eye Symmetry | 15% |
   | Interocular Distance | 15% |
   | Face Ratio | 10% |

   - Assigns a tier: **Godtier** (90+) / **Chad** (75+) / **Decent** (60+) / **Average** (45+) / **Struggle** (0+)
   - Writes the result to **DynamoDB**

2. `ResultsFunction` serves the leaderboard via HTTP API Gateway:
   - `GET /results`: returns all entries sorted by score
   - `DELETE /results/{id}`: removes an entry

3. `frontend/wall.html` is the live leaderboard. Open it in a browser - it polls every 3 seconds and displays ranked cards with photo, metric bars, tier badge, emotion, and age. The host can delete any card in real time.

---

## Project structure

```
.
├── template.yaml                              # Host SAM stack definition
├── samconfig.toml                             # Host deploy config (stack: looksmax-host)
├── Makefile                                   # Build, deploy, log streaming, DB flush
├── requirements.txt                           # Local dev dependencies
├── frontend/
│   ├── wall.html                              # Live leaderboard (open in browser)
│   └── image.png                             # Architecture diagram
├── scripts/
│   └── migrate_photo_refs.py                  # One-time DynamoDB backfill utility
├── functions/
│   ├── receiver/
│   │   ├── app.py                             # SNS handler + DynamoDB write
│   │   ├── looksmax.py                        # Facial scoring algorithm
│   │   └── requirements.txt
│   └── results/
│       ├── app.py                             # GET + DELETE HTTP API handler
│       └── requirements.txt
└── participant_template/
    ├── template.yaml                          # Participant SAM stack definition
    ├── samconfig.toml                         # Participant deploy config
    └── functions/
        └── upload_and_analyze/
            ├── app.py                         # S3 event handler: Rekognition + SNS publish
            └── requirements.txt
```

---

## Setup

### Prerequisites

- AWS CLI configured with credentials
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) installed

### 1. Deploy the host stack

Run once from the repo root:

```bash
sam build && sam deploy
```

Copy the `ApiEndpoint` value from the stack outputs. Open `frontend/wall.html` and paste it as the value of `API_ENDPOINT` near the top of the script block. Then open the file in a browser to see the live leaderboard.

### 2. Deploy your participant stack

From inside `participant_template/`, edit `functions/upload_and_analyze/app.py` and fill in the two required values:

```python
NAME      = "your_name"           # your display name on the leaderboard
TOPIC_ARN = "arn:aws:sns:eu-west-3:<host-account-id>:looksmax-submit"
```

The host's `SubmitTopicArn` output contains the exact ARN to use.

Then build and deploy:

```bash
cd participant_template
sam build && sam deploy
```

Upload your photo to your S3 bucket (the bucket name is in the participant stack outputs):

```bash
aws s3 cp your_photo.jpg s3://participant-photos-<account-id>-eu-west-3/
```

---

## Host utilities

```bash
# Build the host stack
make build

# Build and deploy the host stack
make deploy

# Build and deploy the participant stack
make participant-deploy

# Stream live Lambda logs
make logs-receiver
make logs-upload

# Wipe all entries from DynamoDB
make flush

# Remove local .aws-sam build artifacts
make clean
```

### One-time migration

If you have existing DynamoDB records with expired presigned URLs (missing `photo_bucket`/`photo_key`), run the backfill script:

```bash
# Preview what would be updated
python scripts/migrate_photo_refs.py --dry-run

# Apply
python scripts/migrate_photo_refs.py
```
