<?php

namespace App\Http\Controllers;

use App\Models\ConfigExport;
use App\Models\Device;
use App\Support\Jobs;

class ConfigExportController extends Controller
{
    /** Lance l'export de la configuration de l'équipement (tâche du moteur). */
    public function store(Device $device)
    {
        abort_unless($device->plugin && $device->host, 422, 'Équipement non géré par un plug-in.');
        $job = Jobs::dispatch('export', $device, []);

        return response()->json(['job' => $job]);
    }

    /** Téléchargement d'un export (contient des éléments sensibles : réservé aux opérateurs et administrateurs). */
    public function download(ConfigExport $export)
    {
        Jobs::audit('config.export.download', $export->device?->name, ['export' => $export->id]);
        $type = $export->format === 'json' ? 'application/json' : 'text/plain';

        return response($export->content, 200, [
            'Content-Type' => $type.'; charset=utf-8',
            'Content-Disposition' => 'attachment; filename="'.$export->filename().'"',
            'X-Content-Type-Options' => 'nosniff',
        ]);
    }
}
