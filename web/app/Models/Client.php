<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

class Client extends Model
{
    public $timestamps = false;

    protected $guarded = ['id'];

    // résultat d'analyse (volumineux) : renvoyé seulement par la fiche détail
    protected $hidden = ['scan'];

    protected function casts(): array
    {
        return [
            'online' => 'boolean',
            'via_uplink' => 'boolean',
            'first_seen_at' => 'datetime',
            'last_seen_at' => 'datetime',
            'scan' => 'array',
            'scanned_at' => 'datetime',
            'dhcp' => 'array',
        ];
    }

    public function device(): BelongsTo
    {
        return $this->belongsTo(Device::class);
    }
}
