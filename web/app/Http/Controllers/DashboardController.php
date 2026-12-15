<?php

namespace App\Http\Controllers;

use App\Models\SavedDashboard;
use App\Support\Dashboard;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Illuminate\Support\Str;
use Illuminate\Validation\Rule;
use Inertia\Inertia;

class DashboardController extends Controller
{
    /** Tableau de bord personnel, ou un tableau enregistré (?board=id : le sien ou un partagé). */
    public function index(Request $request)
    {
        $user = $request->user();
        $board = null;
        if ($request->filled('board')) {
            $board = SavedDashboard::visibleTo($user)->with('user:id,name')->findOrFail((int) $request->query('board'));
        }
        $layout = Dashboard::layout($board ? $board->layout : $user->dashboard_layout);

        return Inertia::render('Dashboard', [
            'layout' => $layout,
            'defaultLayout' => Dashboard::defaultLayout(),
            // données des seuls widgets affichés (stats, wan, busiest, aps, jobs)
            'data' => Dashboard::data($layout),
            'board' => $board ? $this->present($board, $user) : null,
            'boards' => SavedDashboard::visibleTo($user)->with('user:id,name')->orderBy('name')->get()
                ->map(fn ($b) => $this->present($b, $user))->values(),
        ]);
    }

    private function present(SavedDashboard $b, $user): array
    {
        $mine = $b->editableBy($user);

        return [
            'id' => $b->id, 'name' => $b->name, 'owner' => $b->user?->name, 'mine' => $mine, 'shared' => $b->shared, 'show_clients' => $b->show_clients,
            // lien public : visible de son propriétaire seulement
            'public_url' => $mine ? $b->publicUrl() : null,
        ];
    }

    private static function layoutRules(string $key = 'layout'): array
    {
        return [
            $key => ['present', 'nullable', 'array', 'max:50'],
            "$key.*.id" => ['required', 'string', 'max:40', 'regex:/^[a-z_]+(-[a-z0-9]{1,16})?$/'],
            "$key.*.type" => ['nullable', Rule::in(array_keys(Dashboard::WIDGETS))],
            "$key.*.w" => ['required', 'integer', Rule::in(Dashboard::WIDTHS)],
            "$key.*.cfg" => ['nullable', 'array'],
            "$key.*.cfg.*" => ['integer'],
        ];
    }

    /** Enregistre la disposition du tableau de bord de l'utilisateur ; vide = disposition par défaut. */
    public function layout(Request $request)
    {
        $data = $request->validate(self::layoutRules());
        $layout = $data['layout'] === null ? null : Dashboard::layout($data['layout']);
        $request->user()->update(['dashboard_layout' => $layout]);

        return response()->noContent();
    }

    /** Enregistre une disposition sous un nom ; un administrateur peut la partager avec tous les utilisateurs. */
    public function store(Request $request)
    {
        $data = $request->validate(['name' => ['required', 'string', 'max:100'], 'shared' => ['boolean']] + self::layoutRules());
        $user = $request->user();
        $board = SavedDashboard::create([
            'user_id' => $user->id, 'name' => $data['name'],
            'layout' => Dashboard::layout($data['layout'] ?? null),
            'shared' => $user->role === 'admin' && ($data['shared'] ?? true),
        ]);
        Jobs::audit('dashboard.create', $board->name);

        return response()->json(['id' => $board->id]);
    }

    public function update(Request $request, SavedDashboard $board)
    {
        $user = $request->user();
        abort_unless($board->editableBy($user), 403);
        $rules = ['name' => ['sometimes', 'string', 'max:100'], 'shared' => ['sometimes', 'boolean'], 'show_clients' => ['sometimes', 'boolean']];
        if ($request->has('layout')) {
            $rules += self::layoutRules();
        }
        $data = $request->validate($rules);
        if (array_key_exists('layout', $data)) {
            $data['layout'] = Dashboard::layout($data['layout']);
        }
        if ($user->role !== 'admin') {
            unset($data['shared'], $data['show_clients']); // seul un administrateur partage ou règle la page publique
        }
        $board->update($data);

        return response()->json($this->present($board->fresh('user'), $user));
    }

    public function destroy(Request $request, SavedDashboard $board)
    {
        abort_unless($board->editableBy($request->user()) || $request->user()->role === 'admin', 403);
        Jobs::audit('dashboard.delete', $board->name);
        $board->delete();

        return response()->noContent();
    }

    /** Lien public (sans authentification) : créé ou renouvelé ; administrateurs, sur leurs propres tableaux. */
    public function publish(Request $request, SavedDashboard $board)
    {
        abort_unless($board->editableBy($request->user()), 403);
        $board->update(['public_token' => Str::random(40)]);
        Jobs::audit('dashboard.publish', $board->name);

        return response()->json(['public_url' => $board->publicUrl()]);
    }

    public function unpublish(Request $request, SavedDashboard $board)
    {
        abort_unless($board->editableBy($request->user()), 403);
        $board->update(['public_token' => null]);
        Jobs::audit('dashboard.unpublish', $board->name);

        return response()->json(['public_url' => null]);
    }
}
