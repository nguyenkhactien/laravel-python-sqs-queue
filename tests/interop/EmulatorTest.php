<?php

namespace Interop;

use Illuminate\Queue\Events\JobExceptionOccurred;
use Illuminate\Queue\Events\JobFailed;
use Orchestra\Testbench\TestCase;

/** Runs `queue:work` on jobs that dispatch.py sent to the AWS Emulator. */
final class EmulatorTest extends TestCase
{
    protected function defineEnvironment($app): void
    {
        $this->assertStringStartsWith('https://127.0.0.1:', (string) getenv('AWS_ENDPOINT_URL'));

        $app['config']->set('queue.failed.driver', 'null');
        $app['config']->set('queue.connections.sqs', [
            'driver' => 'sqs',
            'prefix' => 'https://sqs.us-east-1.amazonaws.com/000000000000',
            'queue' => 'default',
            'region' => 'us-east-1',
            'http' => ['timeout' => 60, 'connect_timeout' => 60, 'verify' => getenv('AWS_CA_BUNDLE')],
        ]);
    }

    private function work(string $queue, int $jobs): void
    {
        Seen::$data = [];

        $this->artisan('queue:work', [
            'connection' => 'sqs', '--queue' => $queue, '--max-jobs' => $jobs, '--max-time' => 15, '--sleep' => 1,
        ])->run();
    }

    public function test_job_runs(): void
    {
        $this->work('data', 1);

        $this->assertSame(['a', 'b', 'c'], Seen::$data);
    }

    public function test_failing_job_is_retried_and_then_fails(): void
    {
        $attempts = 0;
        $failed = 0;
        $this->app['events']->listen(JobExceptionOccurred::class, function () use (&$attempts) {
            $attempts++;
        });
        $this->app['events']->listen(JobFailed::class, function () use (&$failed) {
            $failed++;
        });

        $this->work('retries', 2);

        $this->assertSame([2, 1], [$attempts, $failed]);
    }

    public function test_fifo_jobs_run_in_order(): void
    {
        $this->work('orders.fifo', 3);

        $this->assertSame([1, 2, 3], Seen::$data);
    }
}
