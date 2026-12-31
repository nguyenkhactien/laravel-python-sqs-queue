# Laravel Python SQS Queue

Dispatch Laravel jobs from Python. Your Python service puts a job on SQS, and your existing `php artisan queue:work` runs it like any other job.

```bash
pip install laravel-python-sqs-queue
```

Works with Python 3.8+ and Laravel 11, 12 and 13. Every change is tested by sending jobs from Python to the AWS Emulator and running them with the real `queue:work` of each Laravel version.

## Quick start

The Laravel job:

```php
class SendReport implements ShouldQueue
{
    use Dispatchable, InteractsWithQueue, Queueable, SerializesModels;

    public function __construct(public int $userId, public array $filters) {}

    public function handle(): void
    {
        // ...
    }
}
```

Dispatch it from Python. The keys are the property names of the PHP class:

```python
from laravel_queue import LaravelJob

job = (
    LaravelJob("App\\Jobs\\SendReport", {"userId": 123, "filters": {"month": "2025-01"}})
    .set_max_tries(3)
    .set_backoff([10, 60])
    .set_timeout(60)
)

job.dispatch_to_sqs("https://sqs.us-east-1.amazonaws.com/000000000000/default")
```

Laravel does not call the constructor when it runs a queued job, so pass every property the job needs, including those with a default value in the constructor.

## Protected and private properties

PHP stores the visibility of a property in the serialized data. Name the properties that are not public, otherwise a job that uses `SerializesModels` fails with "must not be accessed before initialization":

```python
LaravelJob(
    "App\\Jobs\\SendReport",
    {"userId": 123, "filters": {}},
    protected=["filters"],
    private=["userId"],
)
```

## Options

| Method | Effect |
|---|---|
| `set_max_tries(3)` | Attempts before the job fails |
| `set_max_exceptions(2)` | Unhandled exceptions before the job fails |
| `set_timeout(60)` | Seconds one attempt may run |
| `set_backoff(10)`, `set_backoff([10, 60])` | Seconds to wait before a retry, or one value per retry |
| `set_retry_until(datetime)` | Retry until this time, instead of a number of attempts |
| `set_delay(30)` | Seconds before the first attempt, at most 900 (an SQS limit) |
| `add_tags("report")` | Tags in the payload |
| `add_middleware("App\\Jobs\\Middleware\\Limit")` | Job middleware class names. The job must use `Queueable` |
| `set_message_group("orders")` | Message group, required for a FIFO queue |
| `set_deduplication_id("order-1")` | Deduplication ID for a FIFO queue. Defaults to the job's UUID |

Keep the queue's visibility timeout longer than the job's timeout. Otherwise SQS hands the job to a second worker while the first one is still running it.

## Dispatching

The region comes from the queue URL. Credentials come from the usual boto3 sources, or you can pass `aws_access_key_id`, `aws_secret_access_key` and `aws_session_token`.

To send many jobs, reuse one client:

```python
import boto3

sqs = boto3.client("sqs", region_name="us-east-1")

for user_id in user_ids:
    LaravelJob("App\\Jobs\\SendReport", {"userId": user_id, "filters": {}}).dispatch_to_sqs(queue_url, client=sqs)
```

Any error is raised as `LaravelQueueException`, with the original error in `__cause__`.

## Limits

- Job data can hold strings, integers, floats, booleans, `None`, lists and dictionaries. Eloquent models, dates, enums and other PHP objects are not supported: send an ID or a string and load the object in `handle()`.
- Encrypted jobs, unique jobs, chains and batches are not supported.
- Laravel's Rust framework uses another payload format and is not supported.

## Upgrading from 0.2

- A delay above 900 seconds now raises an error. It used to be shortened to 900 without warning.
- `add_middleware()` now takes effect, so names that are not real classes will fail in the worker.
- Without `aws_region`, the region is read from the queue URL instead of always being `us-east-1`.

## Local development

You can try everything without an AWS account on the [AWS Emulator](https://docs.aws.amazon.com/emulator/latest/userguide/what-is-service.html), the free local copy of the AWS APIs that AWS maintains.

1. Install it on Linux, or build the Docker image on macOS and Windows, with the [official guide](https://docs.aws.amazon.com/emulator/latest/userguide/getting-started.html). With Docker, start it like this (on Linux, add `--user "$(id -u):$(id -g)"`):

```bash
mkdir -p ~/.aws/emulator
docker run --rm --memory=2g -p 127.0.0.1:9297:9297 \
  -e HOME="$HOME" -v "$HOME/.aws/emulator:$HOME/.aws/emulator" aws-emulator
```

2. Set these variables in the terminals that run Python and Laravel. They replace the endpoint and credentials, so your code does not change:

```bash
export AWS_ENDPOINT_URL=https://127.0.0.1:9297
export AWS_SHARED_CREDENTIALS_FILE=~/.aws/emulator/9297/emulator_credentials
export AWS_CONFIG_FILE=~/.aws/emulator/9297/config
export AWS_CA_BUNDLE=~/.aws/emulator/9297/ca.pem
export AWS_DEFAULT_REGION=us-east-1
export SQS_PREFIX=https://sqs.us-east-1.amazonaws.com/000000000000
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_PROFILE
```

3. The AWS SDK for PHP does not read `AWS_CA_BUNDLE`, so add one line to the `sqs` connection in `config/queue.php`. Without the variable, it keeps the normal certificate check:

```php
'http' => ['timeout' => 60, 'connect_timeout' => 60, 'verify' => env('AWS_CA_BUNDLE', true)],
```

Leave `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` empty in Laravel's `.env`, because the emulator rejects any other key.

4. Send a job and run it:

```bash
python example.py
php artisan queue:work sqs
```

## Tests

```bash
pip install -e ".[dev]"
pytest
```

To run the payloads through a Laravel worker (needs PHP and Composer):

```bash
python tests/interop/make_payloads.py > tests/interop/payloads.json
cd tests/interop
composer install
vendor/bin/phpunit --bootstrap vendor/autoload.php WorkerTest.php
```

With the emulator running and its variables set, send real SQS messages and let `queue:work` run them:

```bash
python dispatch.py
vendor/bin/phpunit --bootstrap vendor/autoload.php EmulatorTest.php
```

Restart the emulator before you repeat this test, so the queues are empty.

## License

MIT
