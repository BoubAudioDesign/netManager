<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Database\Eloquent\Relations\HasMany;

class Device extends Model
{
    protected $guarded = ['id'];

    protected function casts(): array
    {
        return [
            'facts' => 'array',
            'is_seed' => 'boolean',
            'isolated' => 'boolean',
            'last_seen_at' => 'datetime',
            'last_sync_at' => 'datetime',
            'snmp_polled_at' => 'datetime',
            'firewall_changed_at' => 'datetime',
            'firewall_synced_at' => 'datetime',
            'poll_requested_at' => 'datetime',
            'map_x' => 'float',
            'map_y' => 'float',
        ];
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
