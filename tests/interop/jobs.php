<?php

namespace Interop;

use Illuminate\Bus\Queueable;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Queue\InteractsWithQueue;
use Illuminate\Queue\SerializesModels;

final class Seen
{
    public static array $data = [];

    public static bool $middleware = false;
}

final class Mark
{
    public function handle(object $job, callable $next): mixed
    {
        Seen::$middleware = true;

        return $next($job);
    }
}

final class DataJob implements ShouldQueue
{
    use InteractsWithQueue, Queueable, SerializesModels;

    public function __construct(
        public string $text,
        public int $number,
        public float $ratio,
        public bool $yes,
        public ?string $nothing,
        public array $items,
    ) {}

    public function handle(): void
    {
        Seen::$data = [$this->text, $this->number, $this->ratio, $this->yes, $this->nothing, $this->items];
    }
}

final class VisibilityJob implements ShouldQueue
{
    use InteractsWithQueue, Queueable, SerializesModels;

    public function __construct(
        public readonly string $public,
        protected string $protected,
        private string $private,
    ) {}

    public function handle(): void
    {
        Seen::$data = [$this->public, $this->protected, $this->private];
    }
}

final class OrderJob implements ShouldQueue
{
    use InteractsWithQueue, Queueable, SerializesModels;

    public function __construct(public int $number) {}

    public function handle(): void
    {
        Seen::$data[] = $this->number;
    }
}

final class FailingJob implements ShouldQueue
{
    use InteractsWithQueue, Queueable, SerializesModels;

    public function handle(): void
    {
        throw new \RuntimeException('failed on purpose');
    }
}
