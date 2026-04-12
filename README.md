# ⚡ AWS Looksmax

A serverless workshop where participants upload a selfie and AWS rates their face — live on a leaderboard.

Built with S3, Lambda, Rekognition, SNS, DynamoDB, and API Gateway.

---

## Architecture

[![Architecture Diagram](https://lucid.app/lucidchart/c1252f86-b6a2-40b6-9621-9993e2338e10/edit?viewport_loc=245%2C-134%2C1923%2C1213%2Cpage1&invitationId=inv_fa40f95e-917b-4b1d-91f7-901153882f78)](https://lucid.app/lucidchart/c1252f86-b6a2-40b6-9621-9993e2338e10/edit?viewport_loc=245%2C-134%2C1923%2C1213%2Cpage1&invitationId=inv_fa40f95e-917b-4b1d-91f7-901153882f78)

There are two stacks: a **host stack** (deployed once) and a **participant stack** (each attendee deploys their own).

---

## How it works

### Participant flow
1. Participant deploys `participant_template/` — creates an S3 bucket and a Lambda
2. Participant uploads their photo to their S3 bucket via the AWS console or CLI
3. S3 triggers `UploadAndAnalyzeFunction`, which:
   - Reads the image from S3
   - Calls **Amazon Rekognition** `DetectFaces` to extract facial landmarks, emotions, age range, and smile confidence
   - Generates a presigned S3 URL for the photo (12hr expiry)
   - Publishes name + face data + photo URL to the host's shared **SNS topic**

### Host flow
1. SNS triggers `ReceiverFunction`, which runs the looksmax algorithm:
   - Corrects landmarks for head roll
   - Scores 6 facial metrics with weighted averaging:

   | Metric | Weight |
   |---|---|
   | Canthal Tilt | 20% |
   | Jawline Definition | 20% |
   | Facial Symmetry | 20% |
   | Eye Symmetry | 15% |
   | Interocular Distance | 15% |
   | Face Ratio | 10% |

   - Assigns a tier: **Godtier** / **Chad** / **Decent** / **Average** / **Struggle**
   - Writes the result to **DynamoDB**

2. `ResultsFunction` serves the leaderboard via HTTP API Gateway:
   - `GET /results` — returns all entries
   - `DELETE /results/{id}` — removes an entry

3. `wall.html` is the live leaderboard — it polls every 3 seconds and displays cards sorted by score, with photo, metric bars, tier, emotion, and age range. The host can ✕ any card to delete it from the DB in real time.

---

## Project structure

```
.
├── template.yaml                          # Host stack (SAM)
├── samconfig.toml                         # Host deploy config
├── wall.html                              # Live leaderboard frontend
├── Makefile                               # Helpers: logs, flush DB
├── functions/
│   ├── receiver/
│   │   ├── app.py                         # SNS handler + DynamoDB write
│   │   └── looksmax.py                    # Scoring algorithm
│   └── results/
│       └── app.py                         # GET + DELETE API handler
└── participant_template/
    ├── template.yaml                      # Participant stack (SAM)
    ├── samconfig.toml                     # Participant deploy config
    └── functions/
        └── upload_and_analyze/
            └── app.py                     # S3 → Rekognition → SNS
```

---

## Setup

### Prerequisites
- AWS CLI configured
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)

### Deploy the host stack (run once)

```bash
sam build && sam deploy
```

Note the API endpoint from the outputs — paste it into `wall.html` as `API_ENDPOINT`.

### Deploy your participant stack

```bash
cd participant_template
```

Edit `functions/upload_and_analyze/app.py` and set:
```python
NAME      = "your_name"
TOPIC_ARN = "arn:aws:sns:eu-west-3:<host-account-id>:looksmax-submit"
```

Then deploy:
```bash
sam build && sam deploy
```

Upload your photo to your S3 bucket:
```bash
aws s3 cp your_photo.jpg s3://participant-photos-<account-id>-eu-west-3/
```

---

## Host utilities

```bash
# Stream live Lambda logs
make logs-receiver
make logs-upload

# Wipe all entries from DynamoDB
make flush
```
