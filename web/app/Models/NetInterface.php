<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** Port / interface d'un équipement (table « interfaces », « Interface » étant réservé en PHP). */
class NetInterface extends Model
{
    protected $table = 'interfaces';

    protected $guarded = ['id'];

    protected function casts(): array
    {
        return [
            'physical' => 'boolean',
            'admin_up' => 'boolean',
            'oper_up' => 'boolean',
            'is_uplink' => 'boolean',
            'mac_auth' => 'boolean',
            'mac_auth_multi_vlan' => 'boolean',
            'poe_supported' => 'boolean',
            'poe_power_w' => 'float',
            'poe_max_w' => 'float',
            'tagged_vlans' => 'array',
            'active_vlans' => 'array',
            'link_issue_since' => 'datetime',
        ];
    }

    public function device(): BelongsTo
    {
        return $this->belongsTo(Device::class);
    }
}
