import json
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import pytest

from laravel_queue import (
    LaravelJob,
    LaravelQueueException,
    create_laravel_job_payload,
    push_laravel_job_to_sqs,
)

STANDARD = "https://sqs.ap-northeast-1.amazonaws.com/000000000000/default"
FIFO = STANDARD + ".fifo"


def job(**options):
    return LaravelJob("App\\Jobs\\TestJob", {"text": "xin chào", "user_id": 123}, **options)


def payload(laravel_job):
    return json.loads(laravel_job.get_payload())


def sent(laravel_job, queue_url=STANDARD):
    client = Mock()
    laravel_job.dispatch_to_sqs(queue_url, client=client)
    return client.send_message.call_args.kwargs


def test_payload_describes_the_job():
    data = payload(job())

    assert data["displayName"] == "App\\Jobs\\TestJob"
    assert data["job"] == "Illuminate\\Queue\\CallQueuedHandler@call"
    assert data["data"]["commandName"] == "App\\Jobs\\TestJob"
    assert data["data"]["command"] == (
        'O:16:"App\\Jobs\\TestJob":2:{s:4:"text";s:9:"xin chào";s:7:"user_id";i:123;}'
    )


def test_leading_backslash_is_removed_from_the_class():
    assert payload(LaravelJob("\\App\\Jobs\\TestJob", {}))["displayName"] == "App\\Jobs\\TestJob"


def test_options_reach_the_payload():
    now = datetime.now(timezone.utc)
    data = payload(
        job().set_max_tries(3).set_max_exceptions(2).set_timeout(60).set_backoff(5)
        .set_retry_until(now).add_tags("a", "b")
    )

    assert (data["maxTries"], data["maxExceptions"], data["timeout"]) == (3, 2, 60)
    assert data["backoff"] == 5
    assert data["retryUntil"] == int(now.timestamp())
    assert data["tags"] == ["a", "b"]


def test_backoff_list_uses_the_format_laravel_splits():
    assert payload(job().set_backoff([5, 50]))["backoff"] == "5,50"


def test_visibility_is_part_of_the_property_name():
    command = payload(job(private=["text"], protected=["user_id"]))["data"]["command"]

    assert 's:22:"\0App\\Jobs\\TestJob\0text"' in command
    assert 's:10:"\0*\0user_id"' in command


def test_unknown_private_name_is_rejected():
    with pytest.raises(LaravelQueueException, match="missing"):
        job(private=["missing"]).get_payload()


def test_middleware_is_stored_on_the_job_object():
    command = payload(job().add_middleware("App\\Jobs\\Middleware\\Limit"))["data"]["command"]

    assert 's:10:"middleware";a:1:{i:0;s:25:"App\\Jobs\\Middleware\\Limit";}' in command


def test_unsupported_data_is_rejected():
    with pytest.raises(LaravelQueueException):
        LaravelJob("App\\Jobs\\TestJob", {"bad": object()}).get_payload()


def test_standard_queue_message():
    message = sent(job().set_delay(900))

    assert message["QueueUrl"] == STANDARD
    assert message["DelaySeconds"] == 900
    assert "MessageGroupId" not in message


def test_delay_above_the_sqs_limit_is_rejected():
    with pytest.raises(LaravelQueueException, match="900"):
        sent(job().set_delay(901))


def test_fifo_message_has_group_and_deduplication_id():
    message = sent(job().set_message_group("orders"), FIFO)

    assert message["MessageGroupId"] == "orders"
    assert message["MessageDeduplicationId"] == json.loads(message["MessageBody"])["uuid"]
    assert sent(job().set_message_group("a").set_deduplication_id("x"), FIFO)["MessageDeduplicationId"] == "x"


def test_fifo_without_group_or_with_delay_is_rejected():
    with pytest.raises(LaravelQueueException, match="set_message_group"):
        sent(job(), FIFO)
    with pytest.raises(LaravelQueueException, match="delay"):
        sent(job().set_message_group("orders").set_delay(5), FIFO)


@pytest.mark.parametrize(
    "queue_url, region, expected",
    [
        (STANDARD, None, "ap-northeast-1"),
        (STANDARD, "eu-west-1", "eu-west-1"),
        ("https://127.0.0.1:9297/000000000000/default", None, "us-east-1"),
    ],
)
def test_region(queue_url, region, expected):
    with patch("boto3.client") as client:
        job().dispatch_to_sqs(queue_url, aws_region=region)

    assert client.call_args.kwargs["region_name"] == expected


def test_original_error_is_kept():
    client = Mock()
    client.send_message.side_effect = RuntimeError("denied")

    with pytest.raises(LaravelQueueException, match="denied") as error:
        job().dispatch_to_sqs(STANDARD, client=client)

    assert isinstance(error.value.__cause__, RuntimeError)


def test_standalone_functions():
    data = json.loads(
        create_laravel_job_payload("App\\Jobs\\TestJob", {"text": "x"}, max_tries=3, private=["text"])
    )
    assert data["maxTries"] == 3
    assert "\0text" in data["data"]["command"]

    with patch("boto3.client") as client:
        push_laravel_job_to_sqs(STANDARD, "App\\Jobs\\TestJob", {"text": "x"})
    client.return_value.send_message.assert_called_once()
