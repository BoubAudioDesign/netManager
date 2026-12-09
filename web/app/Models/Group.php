<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\HasMany;

class Group extends Model
{
    protected $guarded = ['id'];

    protected function casts(): array
    {
        return ['devices' => 'array'];
    }

    public function users(): HasMany
    {
        return $this->hasMany(User::class);
    }

    public function endpoints(): HasMany
    {
        return $this->hasMany(Endpoint::class);
    }

    public function networkUsers(): HasMany
    {
        return $this->hasMany(NetworkUser::class);
    }

    /** Équipements autorisés (null : tous). */
    public function deviceScope(): ?array
    {
        $ids = array_values(array_filter(array_map('intval', $this->devices ?? [])));

        return $ids ?: null;
    }
}
