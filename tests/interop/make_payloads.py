"""Print payloads for WorkerTest.php as JSON."""
import json
from datetime import datetime, timedelta, timezone

from laravel_queue import LaravelJob

DATA = {
    "text": "日本語 Tiếng Việt 🎉", "number": 7, "ratio": 0.1, "yes": True, "nothing": None,
    "items": [1, "two", {"nested": ["v", 3.5]}],
}
SECRET = {"public": "a", "protected": "b", "private": "c"}

JOBS = {
    "data": LaravelJob("Interop\\DataJob", DATA).set_timeout(42),
    "visibility": LaravelJob("Interop\\VisibilityJob", SECRET, private=["private"], protected=["protected"]),
    "middleware": LaravelJob("Interop\\DataJob", DATA).add_middleware("Interop\\Mark"),
    "retries": LaravelJob("Interop\\FailingJob", {}).set_max_tries(3).set_backoff([5, 50]),
    "retry_until": LaravelJob("Interop\\FailingJob", {}).set_retry_until(
        datetime.now(timezone.utc) + timedelta(hours=1)
    ),
}

print(json.dumps({name: json.loads(job.get_payload()) for name, job in JOBS.items()}))
