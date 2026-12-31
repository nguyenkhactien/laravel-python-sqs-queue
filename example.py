"""Send a job to the AWS Emulator. See "Local development" in the README."""
import os

import boto3

from laravel_queue import LaravelJob

if "AWS_ENDPOINT_URL" not in os.environ:
    raise SystemExit("Set the emulator's environment variables first, see the README.")

queue_url = boto3.client("sqs").create_queue(QueueName="default")["QueueUrl"]

job = (
    LaravelJob("App\\Jobs\\SendReport", {"userId": 123, "filters": {"month": "2025-01"}})
    .set_max_tries(3)
    .set_timeout(60)
)

response = job.dispatch_to_sqs(queue_url)
print(f"Sent {response['MessageId']} to {queue_url}")
