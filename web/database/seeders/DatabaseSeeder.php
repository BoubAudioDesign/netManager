<?php

namespace Database\Seeders;

use App\Models\Setting;
use App\Models\User;
use App\Models\Vlan;
use Illuminate\Database\Seeder;
use Illuminate\Support\Facades\Hash;

class DatabaseSeeder extends Seeder
{
    public function run(): void
    {
        User::firstOrCreate(
            ['email' => config('netmanager.admin_email')],
            [
                'name' => 'Administrateur',
                'password' => Hash::make(config('netmanager.admin_password')),
                'role' => 'admin',
            ]
        );

        Vlan::firstOrCreate(['vid' => 1], ['name' => 'Défaut', 'propagate' => false]);

        foreach (['poll_interval' => 300, 'discovery_interval' => 3600] as $key => $value) {
            if (Setting::find($key) === null) {
                Setting::put($key, $value);
            }
        }
    }
}
