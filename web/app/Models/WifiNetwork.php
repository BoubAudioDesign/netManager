<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

class WifiNetwork extends Model
{
    protected $guarded = ['id'];

    protected $hidden = ['passphrase'];

    protected function casts(): array
    {
        return [
            'enabled' => 'boolean',
            'hide_ssid' => 'boolean',
            'is_temporary' => 'boolean',
            'starts_at' => 'datetime',
            'ends_at' => 'datetime',
        ];
    }

    public function controller(): BelongsTo
    {
        return $this->belongsTo(Device::class, 'controller_device_id');
    }
}
