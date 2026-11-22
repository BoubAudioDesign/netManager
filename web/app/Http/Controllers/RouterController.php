<?php

namespace App\Http\Controllers;

use App\Models\Device;
use App\Models\NetInterface;
use App\Support\Presenter;
use Inertia\Inertia;

/** Fonctions routeur (IP, DHCP, DNS, firewall, QoS) : phase 7 — vue de synthèse en attendant. */
class RouterController extends Controller
{
    public function index()
    {
        $router = Device::where('is_seed', true)->first() ?? Device::where('role', 'router')->first();

        return Inertia::render('Router/Index', [
            'router' => $router ? Presenter::device($router) : null,
            'interfaces' => $router
                ? NetInterface::where('device_id', $router->id)->orderBy('position')->get()->map(fn ($i) => Presenter::iface($i))
                : [],
        ]);
    }
}
