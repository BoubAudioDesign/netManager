<?php

namespace App\Support;

use App\Models\AuditLog;
use App\Models\Device;
use App\Models\NetJob;

/** Création des tâches pour le moteur Python + journal d'audit. */
class Jobs
{
    public static function dispatch(string $type, ?Device $device = null, array $payload = [], bool $audit = true): NetJob
    {
        $job = NetJob::create([
            'type' => $type,
            'device_id' => $device?->id,
            'user_id' => auth()->id(),
            'payload' => $payload,
            'status' => 'queued',
        ]);

        $isPreview = (bool) ($payload['dry_run'] ?? false);
        if ($audit && ! $isPreview && ! in_array($type, ['collect', 'test'], true)) {
            self::audit("job.$type", $device?->name, ['job_id' => $job->id] + self::redact($payload));
        }

        return $job;
    }

    public static function audit(string $action, ?string $target = null, array $details = []): void
    {
        AuditLog::create([
            'user_id' => auth()->id(),
            'action' => $action,
            'target' => $target,
            'details' => self::redact($details),
        ]);
    }

    private static function redact(array $data): array
    {
        array_walk_recursive($data, function (&$value, $key) {
            if (is_string($key) && preg_match('/pass|secret/i', $key)) {
                $value = '••••';
            }
        });

        return $data;
    }
}
