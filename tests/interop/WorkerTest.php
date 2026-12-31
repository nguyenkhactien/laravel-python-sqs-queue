<?php

namespace Interop;

use Aws\CommandInterface;
use Aws\Result;
use Aws\Sqs\SqsClient;
use GuzzleHttp\Promise\Create;
use Illuminate\Queue\SqsQueue;
use Illuminate\Queue\WorkerOptions;
use Orchestra\Testbench\TestCase;

/** Runs payloads made by Python through a real Laravel worker. Only the SQS API is fake. */
final class WorkerTest extends TestCase
{
    /** @return array{list<string>, \Illuminate\Contracts\Queue\Job} the SQS calls and the job */
    private function work(string $name, int $attempt = 1): array
    {
        static $payloads;
        $payloads ??= json_decode(file_get_contents(__DIR__.'/payloads.json'), true, flags: JSON_THROW_ON_ERROR);

        Seen::$data = [];
        Seen::$middleware = false;
        $calls = [];

        $message = [
            'MessageId' => '1',
            'ReceiptHandle' => '1',
            'Body' => json_encode($payloads[$name]),
            'Attributes' => ['ApproximateReceiveCount' => (string) $attempt],
        ];

        $sqs = new SqsClient([
            'region' => 'us-east-1',
            'version' => 'latest',
            'credentials' => ['key' => 'test', 'secret' => 'test'],
            'handler' => function (CommandInterface $command) use (&$calls, $message) {
                $receive = $command->getName() === 'ReceiveMessage';

                if (! $receive) {
                    $calls[] = trim($command->getName().' '.($command['VisibilityTimeout'] ?? ''));
                }

                return Create::promiseFor(new Result($receive ? ['Messages' => [$message]] : []));
            },
        ]);

        $queue = new SqsQueue($sqs, 'default', 'https://sqs.us-east-1.amazonaws.com/000000000000');
        $queue->setContainer($this->app);
        $queue->setConnectionName('sqs');
        $job = $queue->pop();

        try {
            $this->app['queue.worker']->process('sqs', $job, new WorkerOptions(maxTries: 1));
        } catch (\RuntimeException $e) {
            $this->assertSame('failed on purpose', $e->getMessage());
        }

        return [$calls, $job];
    }

    public function test_data_arrives_with_its_types(): void
    {
        [$calls, $job] = $this->work('data');

        $this->assertSame(
            ['日本語 Tiếng Việt 🎉', 7, 0.1, true, null, [1, 'two', ['nested' => ['v', 3.5]]]],
            Seen::$data,
        );
        $this->assertSame(['DeleteMessage'], $calls);
        $this->assertSame(42, $job->timeout());
    }

    public function test_protected_and_private_properties_are_restored(): void
    {
        $this->work('visibility');

        $this->assertSame(['a', 'b', 'c'], Seen::$data);
    }

    public function test_middleware_runs(): void
    {
        $this->work('middleware');

        $this->assertTrue(Seen::$middleware);
        $this->assertNotSame([], Seen::$data);
    }

    public function test_tries_and_backoff_are_followed(): void
    {
        $this->assertSame(['ChangeMessageVisibility 5'], $this->work('retries', 1)[0]);
        $this->assertSame(['ChangeMessageVisibility 50'], $this->work('retries', 2)[0]);

        [$calls, $job] = $this->work('retries', 3);
        $this->assertSame(['DeleteMessage'], $calls);
        $this->assertTrue($job->hasFailed());
    }

    public function test_retry_until_replaces_the_attempt_limit(): void
    {
        $this->assertFalse($this->work('retry_until', 9)[1]->hasFailed());
    }
}
