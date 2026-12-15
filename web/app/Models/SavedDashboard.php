<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** Tableau de bord enregistré (table dashboards) ; la disposition suit App\Support\Dashboard::layout. */
class SavedDashboard extends Model
{
    protected $table = 'dashboards';

    protected $fillable = ['user_id', 'name', 'layout', 'shared', 'show_clients', 'public_token'];

    protected function casts(): array
    {
        return ['layout' => 'array', 'shared' => 'boolean', 'show_clients' => 'boolean'];
    }

    public function user(): BelongsTo
    {
        return $this->belongsTo(User::class);
    }

    /** Visibles par un utilisateur : les siens et ceux partagés. */
    public function scopeVisibleTo(Builder $q, User $user): Builder
    {
        return $q->where(fn ($w) => $w->where('user_id', $user->id)->orWhere('shared', true));
    }

    public function editableBy(User $user): bool
    {
        return (int) $this->user_id === (int) $user->id;
    }

    public function publicUrl(): ?string
    {
        return $this->public_token ? url('/d/'.$this->public_token) : null;
    }
}
