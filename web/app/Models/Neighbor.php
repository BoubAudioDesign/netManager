<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

class Neighbor extends Model
{
    protected $guarded = ['id'];

    public function device(): BelongsTo
    {
        return $this->belongsTo(Device::class);
    }

    public function remoteDevice(): BelongsTo
    {
        return $this->belongsTo(Device::class, 'remote_device_id');
    }
}
