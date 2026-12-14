<?php

namespace App\Support;

use App\Models\AuditLog;
use App\Models\Device;
use App\Models\NetJob;

/** Création des tâches pour le moteur Python + journal d'audit. */
class Jobs
{
    /** Tâches de mise à jour du firmware (file dédiée du worker). */
    public const FIRMWARE = ['firmware_upgrade', 'firmware_reboot'];

    /** Tâches qui ne modifient pas la configuration : permises pendant une mise à jour du firmware. */
    public const READ_ONLY = ['collect', 'test', 'export', 'firewall_read', 'client_scan', 'firmware_check'];

    public static function dispatch(string $type, ?Device $device = null, array $payload = [], bool $audit = true): NetJob
    {
        // verrou : aucune modification de configuration d'un équipement pendant la mise à jour de son firmware
        if ($device && ! in_array($type, self::READ_ONLY, true) && ! in_array($type, self::FIRMWARE, true)
            && self::firmwareJob($device)) {
            abort(423, "Mise à jour du firmware en cours sur {$device->name} : modification de configuration impossible jusqu'à sa fin.");
        }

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

    /** Tâche de firmware en file ou en cours sur l'équipement (verrou de configuration). */
    public static function firmwareJob(Device $device): ?NetJob
    {
        return NetJob::where('device_id', $device->id)->whereIn('type', self::FIRMWARE)
            ->whereIn('status', ['queued', 'running'])->latest('id')->first();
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
