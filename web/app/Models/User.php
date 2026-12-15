<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Foundation\Auth\User as Authenticatable;

class User extends Authenticatable
{
    public const ROLES = ['viewer' => 1, 'operator' => 2, 'admin' => 3];

    protected $fillable = ['name', 'email', 'password', 'role', 'group_id', 'theme', 'dashboard_layout', 'chart_colors'];

    protected $hidden = ['password', 'remember_token'];

    protected function casts(): array
    {
        return ['password' => 'hashed', 'dashboard_layout' => 'array', 'chart_colors' => 'array'];
    }

    public function group(): BelongsTo
    {
        return $this->belongsTo(Group::class);
    }

    public function hasRole(string $role): bool
    {
        return (self::ROLES[$this->role] ?? 0) >= (self::ROLES[$role] ?? 99);
    }
}
