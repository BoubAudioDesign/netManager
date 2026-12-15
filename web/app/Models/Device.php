<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Database\Eloquent\Relations\HasMany;

class Device extends Model
{
    protected $guarded = ['id'];

    protected static function booted(): void
    {
        // renommage : les ports qui le voient comme voisin prennent le nouveau nom
        static::updated(function (Device $d) {
            if ($d->wasChanged('name')) {
                \App\Support\NeighborNames::refresh($d->id, $d->getOriginal('name'));
            }
        });
    }

    protected function casts(): array
    {
        return [
            'facts' => 'array',
            'is_seed' => 'boolean',
            'isolated' => 'boolean',
            'last_seen_at' => 'datetime',
            'offline_ack_at' => 'datetime',
            'last_sync_at' => 'datetime',
            'snmp_polled_at' => 'datetime',
            'firewall_changed_at' => 'datetime',
            'firewall_synced_at' => 'datetime',
            'poll_requested_at' => 'datetime',
            'map_x' => 'float',
            'map_y' => 'float',
        ];
    }

    /**
     * Hors ligne et acquitté : l'équipement n'a pas été revu depuis l'acquittement (last_seen_at inchangé,
     * comparé en valeur brute pour ne pas dépendre du fuseau horaire).
     */
    public function offlineAcknowledged(): bool
    {
        return $this->status !== 'online' && $this->offline_ack_at !== null
            && $this->getRawOriginal('last_seen_at') === $this->getRawOriginal('offline_ack_seen_at');
    }

    public function interfaces(): HasMany
    {
        return $this->hasMany(NetInterface::class)->orderBy('position')->orderBy('name');
    }

    public function credential(): BelongsTo
    {
        return $this->belongsTo(Credential::class);
    }

    public function neighbors(): HasMany
    {
        return $this->hasMany(Neighbor::class);
    }

    public function clients(): HasMany
    {
        return $this->hasMany(Client::class);
    }

    public function controller(): BelongsTo
    {
        return $this->belongsTo(Device::class, 'managed_by_device_id');
    }

    public function managedAps(): HasMany
    {
        return $this->hasMany(Device::class, 'managed_by_device_id');
    }

    public function isCapsmanController(): bool
    {
        return (bool) ($this->facts['capsman'] ?? false);
    }
}
