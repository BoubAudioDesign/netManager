<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

class InterfaceStat extends Model
{
    public $timestamps = false;

    protected $table = 'interface_stats';

    protected $guarded = ['id'];

    protected function casts(): array
    {
        return ['ts' => 'datetime'];
    }
}
