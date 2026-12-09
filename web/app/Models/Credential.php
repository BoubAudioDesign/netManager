<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

class Credential extends Model
{
    protected $guarded = ['id'];

    // options : réglages propres au transport ; options.snmp_community est chiffrée (jamais envoyée au navigateur)
    protected $hidden = ['secret', 'options'];

    protected $appends = ['has_snmp_community'];

    public function getHasSnmpCommunityAttribute(): bool
    {
        return ! empty($this->options['snmp_community']);
    }

    protected function casts(): array
    {
        return ['use_tls' => 'boolean', 'options' => 'array'];
    }
}
