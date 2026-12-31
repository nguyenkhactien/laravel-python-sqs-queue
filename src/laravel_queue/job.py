import json
import re
import uuid
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Union

import boto3
import phpserialize

from .exceptions import LaravelQueueException

MAX_SQS_DELAY = 900


class LaravelJob:
    """A Laravel queue job, built with a fluent interface.

    ``private`` and ``protected`` name the entries of ``job_data`` whose PHP
    property is not public. Laravel's SerializesModels trait only restores a
    property when its serialized name carries the right visibility.
    """

    def __init__(
        self,
        job_class: str,
        job_data: Dict[str, Any],
        queue: Optional[str] = None,
        private: Iterable[str] = (),
        protected: Iterable[str] = (),
    ):
        self.job_class = job_class.lstrip("\\")
        self.job_data = job_data
        self.queue = queue
        self.private = _names(private)
        self.protected = _names(protected)
        self.max_tries = None
        self.max_exceptions = None
        self.fail_on_timeout = False
        self.backoff = None
        self.timeout = None
        self.retry_until = None
        self.delay = None
        self.message_group_id = None
        self.deduplication_id = None
        self.middleware = []
        self.tags = []
        self._queue_handler = "Illuminate\\Queue\\CallQueuedHandler@call"

    def set_max_tries(self, tries: int) -> "LaravelJob":
        self.max_tries = tries
        return self

    def set_max_exceptions(self, exceptions: int) -> "LaravelJob":
        self.max_exceptions = exceptions
        return self

    def set_timeout(self, seconds: int) -> "LaravelJob":
        self.timeout = seconds
        return self

    def set_retry_until(self, timestamp: Union[int, datetime]) -> "LaravelJob":
        if isinstance(timestamp, datetime):
            self.retry_until = int(timestamp.timestamp())
        else:
            self.retry_until = timestamp
        return self

    def set_backoff(self, seconds: Union[int, List[int]]) -> "LaravelJob":
        """Seconds to wait before a retry, or one value per retry."""
        self.backoff = seconds
        return self

    def set_delay(self, seconds: int) -> "LaravelJob":
        """Seconds before the first attempt. SQS allows at most 900."""
        self.delay = seconds
        return self

    def set_message_group(self, group_id: str) -> "LaravelJob":
        """Message group for a FIFO queue. Required when the queue is FIFO."""
        self.message_group_id = group_id
        return self

    def set_deduplication_id(self, deduplication_id: str) -> "LaravelJob":
        """Deduplication ID for a FIFO queue. Defaults to the job's UUID."""
        self.deduplication_id = deduplication_id
        return self

    def add_tags(self, *tags: str) -> "LaravelJob":
        self.tags.extend(tags)
        return self

    def add_middleware(self, *middleware: str) -> "LaravelJob":
        """Class names of job middleware. The job class must use Queueable."""
        self.middleware.extend(middleware)
        return self

    def _property_name(self, name: str) -> bytes:
        # PHP stores visibility inside the serialized property name.
        if name in self.private:
            name = f"\0{self.job_class}\0{name}"
        elif name in self.protected:
            name = f"\0*\0{name}"
        return name.encode("utf-8")

    def _command(self) -> str:
        unknown = (self.private | self.protected) - set(self.job_data)
        if unknown:
            raise ValueError(f"not in job_data: {', '.join(sorted(unknown))}")

        properties = {self._property_name(k): v for k, v in self.job_data.items()}
        if self.middleware:
            # Laravel reads middleware from the job object, not from the payload.
            properties[b"middleware"] = list(self.middleware)

        job = phpserialize.phpobject(self.job_class.encode("utf-8"), properties)
        return phpserialize.dumps(job).decode("utf-8")

    def get_payload(self) -> str:
        """Generate the JSON payload a Laravel worker expects."""
        try:
            backoff = self.backoff
            if isinstance(backoff, (list, tuple)):
                backoff = ",".join(str(seconds) for seconds in backoff)

            payload = {
                "uuid": str(uuid.uuid4()),
                "displayName": self.job_class,
                "job": self._queue_handler,
                "maxTries": self.max_tries,
                "maxExceptions": self.max_exceptions,
                "failOnTimeout": self.fail_on_timeout,
                "backoff": backoff,
                "timeout": self.timeout,
                "retryUntil": self.retry_until,
                "data": {
                    "commandName": self.job_class,
                    "command": self._command(),
                },
                "tags": self.tags,
            }

            if self.queue:
                payload["queue"] = self.queue

            if self.delay:
                payload["delay"] = self.delay

            return json.dumps(payload)
        except Exception as e:
            raise LaravelQueueException(f"Failed to create job payload: {e}") from e

    def _message(self, queue_url: str) -> Dict[str, Any]:
        body = self.get_payload()
        message: Dict[str, Any] = {"QueueUrl": queue_url, "MessageBody": body}

        if self.delay and self.delay > MAX_SQS_DELAY:
            raise ValueError(f"SQS cannot delay a message by more than {MAX_SQS_DELAY} seconds")

        if queue_url.endswith(".fifo"):
            if not self.message_group_id:
                raise ValueError("a FIFO queue needs set_message_group()")
            if self.delay:
                raise ValueError("a FIFO queue does not support a delay per message")
            message["MessageGroupId"] = self.message_group_id
            message["MessageDeduplicationId"] = self.deduplication_id or json.loads(body)["uuid"]
        elif self.delay:
            message["DelaySeconds"] = self.delay

        return message

    def dispatch_to_sqs(
        self,
        queue_url: str,
        aws_region: Optional[str] = None,
        endpoint_url: Optional[str] = None,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        aws_session_token: Optional[str] = None,
        client: Any = None,
    ) -> Dict[str, Any]:
        """Send the job to SQS.

        Pass ``client`` to reuse one boto3 SQS client for many jobs. Without
        ``aws_region``, the region comes from the queue URL, or is us-east-1.
        """
        try:
            message = self._message(queue_url)

            if client is None:
                client = boto3.client(
                    "sqs",
                    region_name=aws_region or _region(queue_url) or "us-east-1",
                    endpoint_url=endpoint_url,
                    aws_access_key_id=aws_access_key_id,
                    aws_secret_access_key=aws_secret_access_key,
                    aws_session_token=aws_session_token,
                )

            return client.send_message(**message)
        except LaravelQueueException:
            raise
        except Exception as e:
            raise LaravelQueueException(f"Failed to push job to SQS: {e}") from e


def _names(names: Iterable[str]) -> set:
    return {names} if isinstance(names, str) else set(names)


def _region(queue_url: str) -> Optional[str]:
    match = re.match(r"https://sqs\.([a-z0-9-]+)\.amazonaws\.com", queue_url)
    return match.group(1) if match else None


# Maintain backward compatibility
def create_laravel_job_payload(
    job_class: str,
    job_data: Dict[str, Any],
    **kwargs
) -> str:
    return _job(job_class, job_data, kwargs).get_payload()


def push_laravel_job_to_sqs(
    queue_url: str,
    job_class: str,
    job_data: Dict[str, Any],
    aws_region: Optional[str] = None,
    endpoint_url: Optional[str] = None,
    **kwargs
) -> Dict[str, Any]:
    return _job(job_class, job_data, kwargs).dispatch_to_sqs(queue_url, aws_region, endpoint_url)


def _job(job_class: str, job_data: Dict[str, Any], options: Dict[str, Any]) -> LaravelJob:
    options = dict(options)
    job = LaravelJob(
        job_class, job_data, private=options.pop("private", ()), protected=options.pop("protected", ())
    )
    for key, value in options.items():
        if hasattr(job, key):
            setattr(job, key, value)
    return job
