"""Send jobs to the queues that EmulatorTest.php reads."""
import os

import boto3

from laravel_queue import LaravelJob

if not os.environ.get("AWS_ENDPOINT_URL", "").startswith("https://127.0.0.1:"):
    raise SystemExit("Set AWS_ENDPOINT_URL to the emulator first, so nothing is sent to AWS.")

SECRET = {"public": "a", "protected": "b", "private": "c"}

sqs = boto3.client("sqs", region_name="us-east-1")
data = sqs.create_queue(QueueName="data")["QueueUrl"]
retries = sqs.create_queue(QueueName="retries")["QueueUrl"]
fifo = sqs.create_queue(QueueName="orders.fifo", Attributes={"FifoQueue": "true"})["QueueUrl"]

LaravelJob("Interop\\VisibilityJob", SECRET, private=["private"], protected=["protected"]).dispatch_to_sqs(data)
LaravelJob("Interop\\FailingJob", {}).set_max_tries(2).set_backoff([1]).dispatch_to_sqs(retries)

for number in (1, 2, 3):
    LaravelJob("Interop\\OrderJob", {"number": number}).set_message_group("orders").dispatch_to_sqs(fifo, client=sqs)
