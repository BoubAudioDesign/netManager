<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Support\Str;

/** Configuration exportée d'un équipement (texte de la configuration courante, ou instantané JSON en SNMP). */
class ConfigExport extends Model
{
    public $timestamps = false;

    protected $guarded = ['id'];

    protected function casts(): array
    {
        return ['created_at' => 'datetime', 'checked_at' => 'datetime'];
    }

    public function device(): BelongsTo
    {
        return $this->belongsTo(Device::class);
    }

    public function user(): BelongsTo
    {
        return $this->belongsTo(User::class);
    }

    /** « sw-main_2026-12-08_1630.cfg » */
    public function filename(): string
    {
        $when = $this->created_at?->copy()->setTimezone(config('netmanager.timezone', 'Europe/Paris'));

        return Str::slug($this->device?->name ?: 'equipement').'_'.$when?->format('Y-m-d_Hi').'.'.$this->extension;
    }
}
