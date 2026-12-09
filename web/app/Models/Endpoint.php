<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** Device autorisé sur le réseau, identifié par son adresse MAC (authentification MAC / RADIUS). */
class Endpoint extends Model
{
    protected $guarded = ['id', 'mac_norm'];

    protected function casts(): array
    {
        return [
            'enabled' => 'boolean',
            'expires_at' => 'datetime',
            'last_auth_at' => 'datetime',
        ];
    }

    public static function normalizeMac(?string $mac): ?string
    {
        $hex = strtolower(preg_replace('/[^0-9a-fA-F]/', '', (string) $mac));

        return strlen($hex) === 12 ? $hex : null;
    }

    public static function formatMac(string $norm): string
    {
        return strtoupper(implode(':', str_split($norm, 2)));
    }

    protected static function booted(): void
    {
        static::saving(function (Endpoint $e) {
            $norm = self::normalizeMac($e->mac);
            $e->mac_norm = $norm;
            $e->mac = self::formatMac($norm);
        });
    }

    public function group(): BelongsTo
    {
        return $this->belongsTo(Group::class);
    }

    public function networkUser(): BelongsTo
    {
        return $this->belongsTo(NetworkUser::class);
    }

    public function effectiveVlan(): ?int
    {
        return $this->vlan_vid ?? $this->networkUser?->default_vlan_vid;
    }

    public function status(): string
    {
        if (! $this->enabled) {
            return 'disabled';
        }

        return $this->expires_at && $this->expires_at->isPast() ? 'expired' : 'active';
    }
}
