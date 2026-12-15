<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** Liste d'adresses d'un routeur gérée par netManager (entrées statiques : [{address, comment, enabled}]). */
class AddressList extends Model
{
    protected $guarded = ['id'];

    protected function casts(): array
    {
        return ['entries' => 'array'];
    }

    public function device(): BelongsTo
    {
        return $this->belongsTo(Device::class);
    }
}
