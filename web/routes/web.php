<?php

use App\Http\Controllers\AccessController;
use App\Http\Controllers\AddressListController;
use App\Http\Controllers\AuthController;
use App\Http\Controllers\BugTrackController;
use App\Http\Controllers\EndpointController;
use App\Http\Controllers\ListOrderController;
use App\Http\Controllers\FirewallController;
use App\Http\Controllers\FirmwareController;
use App\Http\Controllers\NatController;
use App\Http\Controllers\NetworkUserController;
use App\Http\Controllers\ClientController;
use App\Http\Controllers\ConfigExportController;
use App\Http\Controllers\CredentialController;
use App\Http\Controllers\DashboardController;
use App\Http\Controllers\PublicDashboardController;
use App\Http\Controllers\TrafficController;
use App\Http\Controllers\DeviceController;
use App\Http\Controllers\InterfaceController;
use App\Http\Controllers\JobController;
use App\Http\Controllers\JournalController;
use App\Http\Controllers\QosController;
use App\Http\Controllers\RouterController;
use App\Http\Controllers\SettingsController;
use App\Http\Controllers\TopologyController;
use App\Http\Controllers\UserController;
use App\Http\Controllers\VlanController;
use App\Http\Controllers\WifiController;
use Illuminate\Support\Facades\Route;

Route::middleware('guest')->group(function () {
    Route::get('/login', [AuthController::class, 'show'])->name('login');
    Route::post('/login', [AuthController::class, 'login'])->middleware('throttle:10,1');
});

// tableau de bord publié par lien, sans authentification (écran de contrôle) : lecture seule, données limitées
// aux ports, liaisons et équipements affichés. Pas de limite de débit : le compteur du cache fichier n'est pas
// atomique et restait bloqué (429 permanent) sous les appels parallèles de la page ; protection = jeton de 40 caractères.
Route::prefix('/d/{token}')->where(['token' => '[A-Za-z0-9]{40}'])->group(function () {
    Route::get('/', [PublicDashboardController::class, 'show']);
    Route::get('/traffic/catalog', [PublicDashboardController::class, 'catalog']);
    Route::get('/traffic/live', [PublicDashboardController::class, 'live']);
    Route::get('/traffic/devices/{device}/interfaces', [PublicDashboardController::class, 'interfaces']);
    Route::get('/traffic/interfaces/{interface}/series', [PublicDashboardController::class, 'series']);
    Route::get('/traffic/interfaces/{interface}/attached', [PublicDashboardController::class, 'attached']);
});

Route::middleware('auth')->group(function () {
    Route::post('/logout', [AuthController::class, 'logout']);
    Route::get('/bugtrack/token', [BugTrackController::class, 'token']);
    Route::put('/me/theme', [AuthController::class, 'theme']);
    Route::put('/me/chart-colors', [AuthController::class, 'chartColors']);
    Route::put('/me/list-orders/{key}', [ListOrderController::class, 'update']);
    Route::put('/me/dashboard-layout', [DashboardController::class, 'layout']);
    Route::post('/dashboards', [DashboardController::class, 'store']);
    Route::put('/dashboards/{board}', [DashboardController::class, 'update']);
    Route::delete('/dashboards/{board}', [DashboardController::class, 'destroy']);

    // ---- Lecture (tous les rôles)
    Route::get('/', [DashboardController::class, 'index']);
    Route::get('/topology', [TopologyController::class, 'index']);
    Route::get('/devices', [DeviceController::class, 'index']);
    Route::get('/devices/{device}', [DeviceController::class, 'show']);
    Route::get('/devices/{device}/panel', [DeviceController::class, 'panel']);
    Route::get('/clients', [ClientController::class, 'index']);
    Route::get('/clients/{key}/details', [ClientController::class, 'details']);
    Route::get('/wifi', [WifiController::class, 'index']);
    Route::get('/vlans', [VlanController::class, 'index']);
    Route::get('/vlans/{vlan}/leases', [VlanController::class, 'leases']);
    Route::get('/router', [RouterController::class, 'index']);
    Route::get('/journal', [JournalController::class, 'index']);
    Route::get('/access', [AccessController::class, 'index']);
    Route::get('/firewall', [FirewallController::class, 'index']);
    Route::get('/firmware', [FirmwareController::class, 'index']);
    Route::get('/jobs/{job}', [JobController::class, 'show']);
    Route::get('/interfaces/trunks', [InterfaceController::class, 'trunks']);
    Route::get('/traffic', [TrafficController::class, 'index']);
    Route::get('/traffic/catalog', [TrafficController::class, 'catalog']);
    Route::get('/traffic/live', [TrafficController::class, 'live']);
    Route::get('/traffic/devices/{device}/interfaces', [TrafficController::class, 'interfaces']);
    Route::get('/traffic/interfaces/{interface}/series', [TrafficController::class, 'series']);
    Route::get('/traffic/interfaces/{interface}/attached', [TrafficController::class, 'attached']);

    // ---- Exploitation
    Route::middleware(['role:operator', 'scope'])->group(function () {
        Route::get('/devices/{device}/log', [DeviceController::class, 'logWindow']);
        Route::get('/devices/{device}/log/feed', [DeviceController::class, 'logFeed']);
        Route::post('/traffic/links', [TrafficController::class, 'store']);
        Route::put('/traffic/links/{link}', [TrafficController::class, 'update']);
        Route::delete('/traffic/links/{link}', [TrafficController::class, 'destroy']);
        Route::post('/devices/{device}/sync', [DeviceController::class, 'sync']);
        Route::post('/devices/{device}/test', [DeviceController::class, 'test']);
        Route::post('/devices/{device}/snmp', [DeviceController::class, 'snmp']);
        Route::post('/devices/{device}/mac-auth', [DeviceController::class, 'macAuth']);
        Route::post('/devices/{device}/save-config', [DeviceController::class, 'saveConfig']);
        Route::post('/devices/{device}/export', [ConfigExportController::class, 'store']);
        Route::get('/exports/{export}/download', [ConfigExportController::class, 'download']);
        Route::post('/devices/{device}/adopt',[DeviceController::class, 'adopt']);
        Route::post('/devices/{device}/ignore', [DeviceController::class, 'ignore']);
        Route::post('/devices/{device}/offline-ack', [DeviceController::class, 'offlineAck']);
        Route::delete('/devices/{device}/offline-ack', [DeviceController::class, 'offlineUnack']);
        Route::post('/devices/{device}/neighbors/add', [DeviceController::class, 'addNeighbor']);
        Route::post('/devices/{device}/restore', [DeviceController::class, 'restore']);
        Route::put('/devices/{device}/position', [DeviceController::class, 'position']);
        Route::delete('/devices/{device}/position', [DeviceController::class, 'resetPosition']);
        Route::put('/topology/positions', [TopologyController::class, 'positions']);
        Route::put('/devices/{device}/interfaces/bulk', [InterfaceController::class, 'bulk']);
        Route::put('/devices/{device}/interfaces/{interface}',[InterfaceController::class, 'update'])->scopeBindings();
        Route::post('/devices/{device}/interfaces/{interface}/poe-cycle', [InterfaceController::class, 'poeCycle'])->scopeBindings();
        Route::post('/devices/{device}/interfaces/{interface}/bounce', [InterfaceController::class, 'bounce'])->scopeBindings();
        Route::put('/devices/{device}/poe', [InterfaceController::class, 'poeGlobal']);
        Route::post('/discovery/run', [DeviceController::class, 'discover']);
        Route::post('/jobs/{job}/confirm', [JobController::class, 'confirm']);

        Route::post('/wifi/networks', [WifiController::class, 'store']);
        Route::post('/wifi/access-list', [WifiController::class, 'accessList']);
        Route::get('/wifi/networks/{network}/qr', [WifiController::class, 'qr']);
        Route::put('/wifi/networks/{network}', [WifiController::class, 'update']);
        Route::delete('/wifi/networks/{network}', [WifiController::class, 'destroy']);

        Route::post('/vlans', [VlanController::class, 'store']);
        Route::put('/vlans/{vlan}', [VlanController::class, 'update']);
        Route::delete('/vlans/{vlan}', [VlanController::class, 'destroy']);
        Route::post('/vlans/propagate', [VlanController::class, 'propagate']);
        Route::post('/vlans/{vlan}/plan', [VlanController::class, 'plan']);
        Route::post('/vlans/{vlan}/deploy', [VlanController::class, 'deploy']);
        Route::post('/vlans/{vlan}/zone', [VlanController::class, 'zone']);

        // pare-feu
        Route::post('/firewall/{device}/rules', [FirewallController::class, 'store']);
        Route::post('/firewall/{device}/block-client', [FirewallController::class, 'blockClient']);
        Route::delete('/firewall/{device}/block-client/{client}', [FirewallController::class, 'unblockClient']);
        Route::delete('/clients/{client}', [ClientController::class, 'destroy']);
        Route::post('/clients/{client}/scan', [ClientController::class, 'scan']);
        Route::put('/firewall/rules/{rule}', [FirewallController::class, 'update']);
        Route::delete('/firewall/rules/{rule}', [FirewallController::class, 'destroy']);
        Route::post('/firewall/rules/{rule}/toggle', [FirewallController::class, 'toggle']);
        Route::post('/firewall/rules/{rule}/move', [FirewallController::class, 'move']);
        Route::post('/firewall/{device}/reorder', [FirewallController::class, 'reorder']);
        Route::post('/firewall/port-groups', [FirewallController::class, 'savePortGroup']);
        Route::put('/firewall/port-groups/{group}', [FirewallController::class, 'savePortGroup']);
        Route::delete('/firewall/port-groups/{group}', [FirewallController::class, 'destroyPortGroup']);
        Route::post('/firewall/{device}/zones', [FirewallController::class, 'saveZone']);
        Route::post('/firewall/{device}/zones/per-vlan', [FirewallController::class, 'zonesPerVlan']);
        Route::put('/firewall/zones/{zone}', [FirewallController::class, 'updateZone']);
        Route::delete('/firewall/zones/{zone}', [FirewallController::class, 'destroyZone']);
        Route::post('/firewall/{device}/zone-policy', [FirewallController::class, 'zonePolicy']);
        Route::delete('/journal/jobs', [JournalController::class, 'clear']);
        Route::post('/firewall/{device}/address-lists', [AddressListController::class, 'store']);
        Route::post('/firewall/{device}/address-lists/adopt', [AddressListController::class, 'adopt']);
        Route::put('/firewall/address-lists/{list}', [AddressListController::class, 'update']);
        Route::delete('/firewall/address-lists/{list}', [AddressListController::class, 'destroy']);
        Route::post('/firewall/{device}/nat', [NatController::class, 'store']);
        Route::post('/firewall/{device}/nat/adopt', [NatController::class, 'adopt']);
        Route::post('/firewall/{device}/nat/reorder', [NatController::class, 'reorder']);
        Route::put('/firewall/nat/{rule}', [NatController::class, 'update']);
        Route::delete('/firewall/nat/{rule}', [NatController::class, 'destroy']);
        Route::post('/firewall/nat/{rule}/toggle', [NatController::class, 'toggle']);
        Route::post('/firewall/{device}/read', [FirewallController::class, 'read']);
        Route::post('/router/{device}/addresses', [RouterController::class, 'saveAddress']);
        Route::post('/router/{device}/addresses/remove', [RouterController::class, 'removeAddress']);
        Route::post('/router/{device}/routes', [RouterController::class, 'saveRoute']);
        Route::post('/router/{device}/routes/remove', [RouterController::class, 'removeRoute']);
        Route::post('/router/{device}/leases', [RouterController::class, 'saveLease']);
        Route::post('/router/{device}/leases/remove', [RouterController::class, 'removeLease']);
        Route::post('/router/{device}/internet/detect', [RouterController::class, 'internetDetect']);
        Route::post('/router/{device}/internet/links', [RouterController::class, 'internetLink']);
        Route::post('/router/{device}/qos/policies', [QosController::class, 'save']);
        Route::post('/router/{device}/qos/policies/{id}/remove', [QosController::class, 'remove'])->whereNumber('id');
        Route::post('/router/{device}/qos/capacity', [QosController::class, 'capacity']);
        Route::post('/firewall/{device}/apply', [FirewallController::class, 'apply']);

        // firmware : images et mises à jour (file dédiée du worker)
        Route::post('/firmware/images', [FirmwareController::class, 'store']);
        Route::delete('/firmware/images/{image}', [FirmwareController::class, 'destroy']);
        Route::post('/devices/{device}/firmware/upgrade', [FirmwareController::class, 'upgrade']);
        Route::post('/devices/{device}/firmware/reboot', [FirmwareController::class, 'reboot']);
        Route::post('/devices/{device}/firmware/check', [FirmwareController::class, 'check']);

        Route::get('/access/options', [AccessController::class, 'options']);
        Route::post('/access/endpoints', [EndpointController::class, 'store']);
        Route::put('/access/endpoints/{endpoint}', [EndpointController::class, 'update']);
        Route::delete('/access/endpoints/{endpoint}', [EndpointController::class, 'destroy']);
        Route::post('/access/users', [NetworkUserController::class, 'store']);
        Route::put('/access/users/{networkUser}', [NetworkUserController::class, 'update']);
        Route::delete('/access/users/{networkUser}', [NetworkUserController::class, 'destroy']);
    });

    // ---- Administration
    Route::middleware('role:admin')->group(function () {
        Route::post('/dashboards/{board}/public', [DashboardController::class, 'publish']);
        Route::delete('/dashboards/{board}/public', [DashboardController::class, 'unpublish']);
        Route::post('/devices', [DeviceController::class, 'store']);
        Route::put('/devices/{device}', [DeviceController::class, 'update']);
        Route::delete('/devices/{device}', [DeviceController::class, 'destroy']);

        Route::get('/settings', [SettingsController::class, 'index']);
        Route::put('/settings', [SettingsController::class, 'update']);
        Route::put('/settings/snmp', [SettingsController::class, 'snmp']);
        Route::put('/settings/snmp/devices/{device}/interval', [SettingsController::class, 'pollInterval']);
        Route::put('/journal/filters', [JournalController::class, 'filters']);
        Route::post('/settings/snmp/configure-all', [SettingsController::class, 'snmpConfigureAll']);
        Route::put('/access/settings', [AccessController::class, 'settings']);
        Route::post('/firewall/rules/{rule}/lock', [FirewallController::class, 'lock']);
        Route::post('/firewall/nat/{rule}/lock', [NatController::class, 'lock']);
        Route::post('/credentials', [CredentialController::class, 'store']);
        Route::put('/credentials/{credential}', [CredentialController::class, 'update']);
        Route::delete('/credentials/{credential}', [CredentialController::class, 'destroy']);
        Route::post('/groups', [\App\Http\Controllers\GroupController::class, 'store']);
        Route::put('/groups/{group}', [\App\Http\Controllers\GroupController::class, 'update']);
        Route::delete('/groups/{group}', [\App\Http\Controllers\GroupController::class, 'destroy']);
        Route::put('/groups/{group}/members', [\App\Http\Controllers\GroupController::class, 'members']);
        Route::post('/users', [UserController::class, 'store']);
        Route::put('/users/{user}', [UserController::class, 'update']);
        Route::delete('/users/{user}', [UserController::class, 'destroy']);
    });
});
