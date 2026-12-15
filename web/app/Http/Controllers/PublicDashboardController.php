<?php

namespace App\Http\Controllers;

use App\Models\Device;
use App\Models\MonitoredLink;
use App\Models\NetInterface;
use App\Models\SavedDashboard;
use App\Support\Dashboard;
use App\Support\Traffic;
use Illuminate\Http\Request;
use Inertia\Inertia;

/**
 * Tableau de bord publié par lien (/d/{token}), sans authentification : écran de contrôle. Lecture seule ; les
 * données de trafic ne sont servies que pour les ports, liaisons et équipements affichés par ce tableau.
 */
class PublicDashboardController extends Controller
{
    private function board(string $token): SavedDashboard
    {
        return SavedDashboard::with('user:id,chart_colors')->where('public_token', $token)->firstOrFail();
    }

    public function show(string $token)
    {
        $board = $this->board($token);
        $layout = Dashboard::layout($board->layout);
        $data = Dashboard::data($layout);
        if (isset($data['jobs'])) {
            $data['jobs'] = collect($data['jobs'])->map(fn ($j) => array_merge($j, ['user' => null])); // pas de nom d'utilisateur en public
        }

        return Inertia::render('Public/Dashboard', [
            'name' => $board->name, 'token' => $token, 'showClients' => $board->show_clients, 'layout' => $layout, 'data' => $data,
            'colors' => $board->user?->chart_colors,
        ]);
    }

    public function catalog(string $token)
    {
        $scope = Dashboard::scope(Dashboard::layout($this->board($token)->layout));

        return response()->json([
            'links' => array_values(array_filter(Traffic::links(), fn ($l) => in_array($l['id'], $scope['links'], true))),
            'devices' => array_values(array_filter(TrafficController::devices(), fn ($d) => in_array($d['id'], $scope['devices'], true))),
            'kinds' => Traffic::KINDS,
        ]);
    }

    public function interfaces(string $token, Device $device)
    {
        $scope = Dashboard::scope(Dashboard::layout($this->board($token)->layout));
        abort_unless(in_array($device->id, $scope['devices'], true), 404);

        return app(TrafficController::class)->interfaces($device);
    }

    public function series(Request $request, string $token, NetInterface $interface)
    {
        abort_unless($this->allowed($token, $interface), 404);

        return app(TrafficController::class)->series($request, $interface);
    }

    /** Clients branchés sur un port (nom, IP) : seulement si le tableau l'autorise (réglage « Afficher les clients »). */
    public function attached(string $token, NetInterface $interface)
    {
        abort_unless($this->board($token)->show_clients && $this->allowed($token, $interface), 404);

        return response()->json(Traffic::attached($interface->load('device')));
    }

    public function live(Request $request, string $token)
    {
        $data = $request->validate(['ids' => ['required', 'array', 'max:200'], 'ids.*' => ['integer']]);
        $scope = Dashboard::scope(Dashboard::layout($this->board($token)->layout));
        $ids = NetInterface::whereIn('id', $data['ids'])
            ->where(fn ($q) => $q->whereIn('id', $scope['interfaces'])->orWhereIn('device_id', $scope['devices']))->pluck('id')->all();

        return response()->json(['at' => now()->toIso8601String(), 'interfaces' => $ids ? Traffic::live($ids) : (object) []]);
    }

    private function allowed(string $token, NetInterface $interface): bool
    {
        $scope = Dashboard::scope(Dashboard::layout($this->board($token)->layout));

        return in_array($interface->id, $scope['interfaces'], true) || in_array($interface->device_id, $scope['devices'], true);
    }
}
