<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** Règle de NAT netManager d'un routeur (redirection de port ou NAT source). */
class NatRule extends Model
{
    protected $guarded = ['id'];

    /** action → chaîne RouterOS */
    public const ACTIONS = ['dst-nat' => 'dstnat', 'redirect' => 'dstnat', 'masquerade' => 'srcnat', 'src-nat' => 'srcnat'];

    protected function casts(): array
    {
        return ['enabled' => 'boolean', 'locked' => 'boolean', 'locked_at' => 'datetime'];
    }

    public function device(): BelongsTo
    {
        return $this->belongsTo(Device::class);
    }

    public function lockedBy(): BelongsTo
    {
        return $this->belongsTo(User::class, 'locked_by');
    }
}
