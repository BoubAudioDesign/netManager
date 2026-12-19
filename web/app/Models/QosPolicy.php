<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** Politique de bande passante (décision 0013) : rendue en file simple « nm-qos-<id> » sur le routeur. */
class QosPolicy extends Model
{
    protected $guarded = ['id'];

    protected function casts(): array
    {
        return [
            'enabled' => 'boolean',
            'max_down' => 'integer',
            'max_up' => 'integer',
            'applied_targets' => 'array',
            'applied_at' => 'datetime',
        ];
    }

    public function device(): BelongsTo
    {
        return $this->belongsTo(Device::class);
    }
}
