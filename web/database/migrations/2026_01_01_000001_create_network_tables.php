<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/*
 * Schéma partagé entre l'interface (Laravel) et le moteur Python.
 * Toute modification doit être répercutée dans engine/netmanager_engine/sync.py et jobs.py.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('credentials', function (Blueprint $t) {
            $t->id();
            $t->string('name');
            $t->string('username')->nullable();
            $t->text('secret')->nullable(); // chiffré (libsodium secretbox, clé NM_SECRET_KEY)
            $t->unsignedInteger('port')->nullable();
            $t->boolean('use_tls')->default(true);
            $t->json('options')->nullable();
            $t->timestamps();
        });

        Schema::create('devices', function (Blueprint $t) {
            $t->id();
            $t->string('name');
            $t->string('host')->nullable();
            $t->string('mac', 17)->nullable()->index();
            $t->string('plugin', 64)->nullable();
            $t->string('driver', 64)->nullable(); // forçage du pilote du plug-in
            $t->string('role', 16)->default('other'); // router | switch | ap | other
            $t->string('vendor')->nullable();
            $t->string('model')->nullable();
            $t->string('serial')->nullable();
            $t->string('os_version')->nullable();
            $t->string('status', 16)->default('unknown'); // online | offline | unknown
            $t->string('adoption_state', 16)->default('managed'); // managed | pending | adopting | ignored
            $t->foreignId('credential_id')->nullable()->constrained()->nullOnDelete();
            $t->foreignId('managed_by_device_id')->nullable()->constrained('devices')->nullOnDelete();
            $t->boolean('is_seed')->default(false);
            $t->unsignedBigInteger('uptime_seconds')->nullable();
            $t->unsignedTinyInteger('cpu_load')->nullable();
            $t->json('facts')->nullable();
            $t->timestamp('last_seen_at')->nullable();
            $t->timestamp('last_sync_at')->nullable();
            $t->text('last_error')->nullable();
            $t->double('map_x')->nullable();
            $t->double('map_y')->nullable();
            $t->timestamps();
        });

        Schema::create('interfaces', function (Blueprint $t) {
            $t->id();
            $t->foreignId('device_id')->constrained()->cascadeOnDelete();
            $t->string('name', 64);
            $t->string('type', 32)->default('ether');
            $t->string('mac', 17)->nullable()->index();
            $t->unsignedInteger('position')->default(0);
            $t->boolean('physical')->default(true);
            $t->boolean('admin_up')->default(true);
            $t->boolean('oper_up')->default(false);
            $t->unsignedInteger('speed_mbps')->nullable();
            $t->unsignedInteger('mtu')->nullable();
            $t->string('comment')->nullable();
            $t->string('mode', 16)->default('none'); // access | trunk | routed | none
            $t->unsignedSmallInteger('pvid')->nullable();
            $t->json('tagged_vlans')->nullable();
            $t->boolean('is_uplink')->default(false);
            $t->boolean('poe_supported')->default(false);
            $t->string('poe_mode', 16)->nullable();
            $t->string('poe_status', 32)->nullable();
            $t->decimal('poe_power_w', 6, 2)->nullable();
            $t->unsignedBigInteger('rx_bytes')->nullable();
            $t->unsignedBigInteger('tx_bytes')->nullable();
            $t->unsignedBigInteger('rx_bps')->nullable();
            $t->unsignedBigInteger('tx_bps')->nullable();
            $t->string('neighbor_name')->nullable();
            $t->timestamps();
            $t->unique(['device_id', 'name']);
        });

        Schema::create('interface_stats', function (Blueprint $t) {
            $t->id();
            $t->foreignId('interface_id')->constrained('interfaces')->cascadeOnDelete();
            $t->timestamp('ts');
            $t->unsignedBigInteger('rx_bps');
            $t->unsignedBigInteger('tx_bps');
            $t->index(['interface_id', 'ts']);
        });

        Schema::create('vlans', function (Blueprint $t) {
            $t->id();
            $t->unsignedSmallInteger('vid')->unique();
            $t->string('name');
            $t->string('description')->nullable();
            $t->string('color', 16)->nullable();
            $t->boolean('propagate')->default(true);
            $t->timestamps();
        });

        Schema::create('neighbors', function (Blueprint $t) {
            $t->id();
            $t->foreignId('device_id')->constrained()->cascadeOnDelete();
            $t->string('interface_name', 64);
            $t->string('remote_identity')->nullable();
            $t->string('remote_address')->nullable();
            $t->string('remote_mac', 17)->nullable();
            $t->string('remote_platform')->nullable();
            $t->string('remote_board')->nullable();
            $t->string('remote_version')->nullable();
            $t->string('remote_interface')->nullable();
            $t->foreignId('remote_device_id')->nullable()->constrained('devices')->nullOnDelete();
            $t->timestamps();
        });

        Schema::create('clients', function (Blueprint $t) {
            $t->id();
            $t->string('mac', 17)->unique();
            $t->string('ip', 45)->nullable();
            $t->string('hostname')->nullable();
            $t->string('alias')->nullable();
            $t->string('connection', 16)->default('unknown'); // wired | wifi | unknown
            $t->foreignId('device_id')->nullable()->constrained()->nullOnDelete();
            $t->string('interface_name', 64)->nullable();
            $t->unsignedSmallInteger('vlan')->nullable();
            $t->string('ssid')->nullable();
            $t->smallInteger('signal')->nullable();
            $t->string('tx_rate', 64)->nullable();
            $t->string('rx_rate', 64)->nullable();
            $t->string('uptime', 32)->nullable();
            $t->boolean('online')->default(false);
            $t->timestamp('first_seen_at')->nullable();
            $t->timestamp('last_seen_at')->nullable();
        });

        Schema::create('wifi_networks', function (Blueprint $t) {
            $t->id();
            $t->string('name');
            $t->string('ssid', 32);
            $t->string('security', 16)->default('wpa2-psk'); // wpa2-psk | open
            $t->text('passphrase')->nullable(); // chiffré
            $t->unsignedSmallInteger('vlan_vid')->nullable();
            $t->foreignId('controller_device_id')->nullable()->constrained('devices')->nullOnDelete();
            $t->boolean('enabled')->default(true);
            $t->boolean('hide_ssid')->default(false);
            $t->boolean('is_temporary')->default(false);
            $t->timestamp('starts_at')->nullable();
            $t->timestamp('ends_at')->nullable();
            // draft | scheduled | activating | active | expiring | expired | deleting | error
            $t->string('state', 16)->default('draft');
            $t->string('remote_name', 64)->nullable();
            $t->text('last_error')->nullable();
            $t->timestamps();
        });

        Schema::create('net_jobs', function (Blueprint $t) {
            $t->id();
            $t->string('type', 32);
            $t->foreignId('device_id')->nullable()->constrained()->nullOnDelete();
            $t->foreignId('user_id')->nullable()->constrained()->nullOnDelete();
            $t->json('payload')->nullable();
            $t->string('status', 16)->default('queued')->index(); // queued | running | done | failed
            $t->json('result')->nullable();
            $t->text('error')->nullable();
            $t->timestamp('created_at')->useCurrent();
            $t->timestamp('started_at')->nullable();
            $t->timestamp('finished_at')->nullable();
        });

        Schema::create('audit_logs', function (Blueprint $t) {
            $t->id();
            $t->foreignId('user_id')->nullable()->constrained()->nullOnDelete();
            $t->string('action', 64);
            $t->string('target')->nullable();
            $t->json('details')->nullable();
            $t->timestamp('created_at')->useCurrent();
        });

        Schema::create('settings', function (Blueprint $t) {
            $t->string('key', 64)->primary();
            $t->json('value')->nullable();
        });
    }

    public function down(): void
    {
        foreach (['settings', 'audit_logs', 'net_jobs', 'wifi_networks', 'clients', 'neighbors', 'vlans',
            'interface_stats', 'interfaces', 'devices', 'credentials'] as $table) {
            Schema::dropIfExists($table);
        }
    }
};
