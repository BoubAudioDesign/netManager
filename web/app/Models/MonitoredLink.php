<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** Liaison suivie (page Trafic) : interface mesurée, nommée et typée. */
class MonitoredLink extends Model
{
    protected $guarded = ['id'];

    protected function casts(): array
    {
        return ['invert' => 'boolean'];
    }

    public function netInterface(): BelongsTo
    {
        return $this->belongsTo(NetInterface::class, 'interface_id');
    }
}
