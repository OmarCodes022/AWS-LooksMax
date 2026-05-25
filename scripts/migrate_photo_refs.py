"""
One-time migration: parse photo_bucket and photo_key out of existing
expired presigned URLs and write them back to DynamoDB.

Presigned URL formats produced by boto3:
  virtual-hosted: https://{bucket}.s3.{region}.amazonaws.com/{key}?X-Amz-...
  path-style:     https://s3.{region}.amazonaws.com/{bucket}/{key}?X-Amz-...

Run with:
  python migrate_photo_refs.py [--dry-run]
"""

import sys
import re
import boto3
from urllib.parse import urlparse

TABLE  = "looksmax-results"
REGION = "eu-west-3"

table = boto3.resource("dynamodb", region_name=REGION).Table(TABLE)

VIRTUAL_HOSTED = re.compile(r"^https://([^.]+)\.s3\.[^.]+\.amazonaws\.com/(.+?)(\?|$)")
PATH_STYLE      = re.compile(r"^https://s3\.[^.]+\.amazonaws\.com/([^/]+)/(.+?)(\?|$)")


def parse_s3_url(url):
    if not url:
        return None, None
    m = VIRTUAL_HOSTED.match(url)
    if m:
        return m.group(1), m.group(2)
    m = PATH_STYLE.match(url)
    if m:
        return m.group(1), m.group(2)
    return None, None


def main():
    dry_run = "--dry-run" in sys.argv

    items = []
    response = table.scan()
    items.extend(response.get("Items", []))
    while "LastEvaluatedKey" in response:
        response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"])
        items.extend(response.get("Items", []))

    needs_migration = [i for i in items if not i.get("photo_bucket") and i.get("photo_url")]
    print(f"Total records: {len(items)}, need migration: {len(needs_migration)}")

    updated = 0
    skipped = 0
    for item in needs_migration:
        bucket, key = parse_s3_url(item["photo_url"])
        if not bucket or not key:
            print(f"  SKIP  {item['id']} — could not parse URL: {item['photo_url'][:80]}")
            skipped += 1
            continue

        print(f"  {'DRY ' if dry_run else ''}UPDATE {item['id']} — bucket={bucket} key={key}")
        if not dry_run:
            table.update_item(
                Key={"id": item["id"]},
                UpdateExpression="SET photo_bucket = :b, photo_key = :k",
                ExpressionAttributeValues={":b": bucket, ":k": key},
            )
        updated += 1

    print(f"\nDone. Updated={updated} skipped={skipped}{' (dry run)' if dry_run else ''}")


if __name__ == "__main__":
    main()
