<?php

namespace App\Http\Controllers;

use App\Models\Device;
use App\Models\FirmwareImage;
use App\Models\NetJob;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Inertia\Inertia;

/**
 * Mises à jour de firmware : bibliothèque d'images déposées depuis l'interface et mise à jour des équipements.
 * HP 5130 (Comware 7) : image .ipe servie en TFTP par le worker. MikroTik (RouterOS) : téléchargement direct par
 * l'équipement depuis les serveurs MikroTik, ou paquets .npk de la bibliothèque servis en TFTP.
 * Déroulé dans netmanager_engine/firmware.py et firmware_routeros.py.
 */
class FirmwareController extends Controller
{
    /** Extension des images par plug-in. */
    private const EXTENSIONS = ['comware' => 'ipe', 'mikrotik' => 'npk'];

    /** Canaux de publication de RouterOS. */
    private const CHANNELS = ['stable', 'long-term', 'testing', 'development'];

    public function index()
    {
        $images = FirmwareImage::with('user:id,name')->orderByDesc('release')->orderBy('filename')->get();
        $active = NetJob::whereIn('type', Jobs::FIRMWARE)->whereIn('status', ['queued', 'running'])->get();
        $used = $active->map(fn ($j) => $j->payload['image_id'] ?? null)->filter()->all();
        $last = NetJob::whereIn('type', Jobs::FIRMWARE)->whereIn('id', NetJob::whereIn('type', Jobs::FIRMWARE)
            ->selectRaw('MAX(id)')->groupBy('device_id'))->get()->keyBy('device_id');

        $devices = Device::whereIn('plugin', array_keys(self::EXTENSIONS))->where(fn ($q) => $q->whereNull('adoption_state')
            ->orWhere('adoption_state', '!=', 'ignored'))->orderBy('name')
            ->get(['id', 'name', 'host', 'plugin', 'model', 'os_version', 'status', 'facts'])
            ->map(function (Device $d) use ($last) {
                $job = $last->get($d->id);
                $ros = $d->plugin === 'mikrotik';
                $rb = $ros && ($d->facts['firmware'] ?? null) ? [
                    'current' => $d->facts['firmware'], 'upgrade' => $d->facts['routerboot_upgrade'] ?? null,
                ] : null;

                return [
                    'id' => $d->id, 'name' => $d->name, 'host' => $d->host, 'model' => $d->model,
                    'platform' => $d->plugin, 'version' => $d->os_version, 'status' => $d->status,
                    'release' => $ros ? (explode(' ', (string) $d->os_version)[0] ?: null)
                        : FirmwareImage::parseName((string) $d->os_version)['release'],
                    'family' => $ros ? ($d->facts['npk_arch'] ?? FirmwareImage::archOf($d->facts['architecture'] ?? null))
                        : FirmwareImage::familyOfModel($d->model),
                    'supported' => $ros ? (bool) ($d->facts['firmware_upgrade'] ?? true)
                        : (bool) ($d->facts['firmware_upgrade'] ?? str_starts_with((string) $d->os_version, '7.')),
                    'extras' => $ros ? ($d->facts['ros_packages'] ?? []) : [],
                    'latest' => $ros ? ($d->facts['firmware_latest'] ?? null) : null,
                    'routerboot' => $rb,
                    'pending' => $d->facts['firmware_pending'] ?? null,
                    'job' => $job ? [
                        'id' => $job->id, 'type' => $job->type, 'status' => $job->status, 'error' => $job->error,
                        'progress' => $job->progress, 'result' => $job->result,
                        'image_id' => $job->payload['image_id'] ?? null,
                        'method' => $job->payload['method'] ?? null,
                        'release' => $job->payload['release'] ?? null,
                        'created_at' => $job->created_at?->toIso8601String(),
                        'finished_at' => $job->finished_at?->toIso8601String(),
                    ] : null,
                ];
            });

        return Inertia::render('Firmware/Index', [
            'images' => $images->map(fn (FirmwareImage $i) => [
                'id' => $i->id, 'platform' => $i->platform, 'package' => $i->package, 'filename' => $i->filename, 'size' => $i->size,
                'md5' => $i->md5, 'family' => $i->family, 'release' => $i->release, 'notes' => $i->notes,
                'user' => $i->user?->name, 'created_at' => $i->created_at?->toIso8601String(),
                'in_use' => in_array($i->id, $used),
                'present' => is_file($i->path()),
            ]),
            'devices' => $devices,
            'maxUpload' => $this->maxUpload(),
            'channels' => self::CHANNELS,
        ]);
    }

    /** Dépôt d'une image (un fichier par requête : l'interface envoie les fichiers l'un après l'autre). */
    public function store(Request $request)
    {
        $request->validate(['file' => 'required|file', 'notes' => 'nullable|string|max:255']);
        $file = $request->file('file');
        $name = basename($file->getClientOriginalName());
        $ext = strtolower(pathinfo($name, PATHINFO_EXTENSION));
        $platform = array_search($ext, self::EXTENSIONS, true);
        abort_unless($platform, 422, "Extension .$ext non prise en charge (images acceptées : .".implode(', .', self::EXTENSIONS).')');
        abort_unless(preg_match('/^[A-Za-z0-9._-]{1,128}$/', $name), 422,
            "Nom de fichier « $name » refusé : lettres, chiffres, point, tiret et souligné seulement (c'est le nom écrit sur la flash du switch)");
        // paquets RouterOS complémentaires (ntp, ups…) : quelques centaines de Ko seulement
        $min = $platform === 'mikrotik' ? 32 * 1024 : 1024 * 1024;
        abort_unless($file->getSize() > $min, 422, "« $name » est trop petit pour une image de firmware");
        $info = $platform === 'mikrotik' ? FirmwareImage::parseNpk($name) : FirmwareImage::parseName($name);
        abort_if($platform === 'mikrotik' && ! $info['release'], 422,
            "Nom « $name » non reconnu : garder le nom d'origine du paquet (ex. routeros-7.16.2-arm64.npk)");

        $md5 = md5_file($file->getRealPath());
        if ($same = FirmwareImage::where('md5', $md5)->first()) {
            abort(422, "Image déjà présente sous le nom {$same->filename}");
        }
        abort_if(FirmwareImage::where('filename', $name)->exists(), 422,
            "Une autre image porte déjà le nom $name : la supprimer d'abord");

        $dir = rtrim(config('netmanager.firmware_dir'), '/');
        abort_unless(is_dir($dir) && is_writable($dir), 500, "Dossier des images inaccessible en écriture ($dir) : relancer deploy/install.sh");
        $file->move($dir, $name);
        @chmod("$dir/$name", 0644);

        $image = FirmwareImage::create($info + [
            'platform' => $platform, 'filename' => $name, 'size' => filesize("$dir/$name"), 'md5' => $md5,
            'notes' => $request->input('notes'), 'user_id' => auth()->id(),
        ]);
        Jobs::audit('firmware.upload', $name, ['size' => $image->size, 'md5' => $md5]);

        return response()->json(['image' => $image]);
    }

    public function destroy(FirmwareImage $image)
    {
        $busy = NetJob::whereIn('type', Jobs::FIRMWARE)->whereIn('status', ['queued', 'running'])
            ->get()->contains(fn ($j) => ($j->payload['image_id'] ?? null) == $image->id);
        abort_if($busy, 409, "Image en cours d'utilisation par une mise à jour");
        if (is_file($image->path())) {
            @unlink($image->path());
        }
        Jobs::audit('firmware.delete', $image->filename, ['md5' => $image->md5]);
        $image->delete();

        return response()->json(['ok' => true]);
    }

    /** Lance la mise à jour d'un switch : sauvegarde, transfert, installation (le redémarrage reste à confirmer). */
    public function upgrade(Request $request, Device $device)
    {
        abort_unless(self::EXTENSIONS[$device->plugin] ?? null, 422, "Mise à jour du firmware non prise en charge pour le plug-in {$device->plugin}");
        $ros = $device->plugin === 'mikrotik';
        $data = $request->validate([
            'method' => 'nullable|in:auto,manual',
            'channel' => 'nullable|in:'.implode(',', self::CHANNELS),
            'image_id' => [$ros && $request->input('method') === 'auto' ? 'nullable' : 'required', 'exists:firmware_images,id'],
            'cleanup' => 'boolean',
            'delete_ipe' => 'boolean',
        ]);

        if ($ros && ($data['method'] ?? 'manual') === 'auto') {
            $this->ensureIdle($device);

            return response()->json(['job' => Jobs::dispatch('firmware_upgrade', $device, [
                'method' => 'auto', 'channel' => $data['channel'] ?? null,
            ])]);
        }

        $image = FirmwareImage::findOrFail($data['image_id']);
        abort_unless($image->platform === $device->plugin, 422, "Image {$image->filename} non prévue pour cet équipement");
        abort_unless(is_file($image->path()), 422, "Fichier {$image->filename} absent du serveur");
        if ($ros) {
            abort_unless(($image->package ?? 'routeros') === 'routeros', 422,
                'Choisir le paquet principal routeros (les paquets complémentaires suivent automatiquement)');
            $family = $device->facts['npk_arch'] ?? FirmwareImage::archOf($device->facts['architecture'] ?? null);
            abort_if($family && $image->family && $family !== $image->family, 422,
                "Paquet prévu pour l'architecture {$image->family}, {$device->name} est en $family");
        } else {
            $family = FirmwareImage::familyOfModel($device->model);
            abort_if($family && $image->family && strcasecmp($family, $image->family) !== 0, 422,
                "Image prévue pour la famille {$image->family}, {$device->name} est un $family");
        }
        $this->ensureIdle($device);

        $job = Jobs::dispatch('firmware_upgrade', $device, [
            'method' => 'manual', 'image_id' => $image->id, 'filename' => $image->filename, 'release' => $image->release,
            'cleanup' => (bool) ($data['cleanup'] ?? false), 'delete_ipe' => (bool) ($data['delete_ipe'] ?? false),
        ]);

        return response()->json(['job' => $job]);
    }

    /** Redémarrage proposé en fin de mise à jour : active la nouvelle version, suivi jusqu'au retour du switch. */
    public function reboot(Request $request, Device $device)
    {
        abort_unless(self::EXTENSIONS[$device->plugin] ?? null, 422, "Redémarrage non pris en charge pour le plug-in {$device->plugin}");
        $data = $request->validate(['routerboot' => 'boolean']);
        $this->ensureIdle($device);
        $pending = $device->facts['firmware_pending'] ?? null;

        return response()->json(['job' => Jobs::dispatch('firmware_reboot', $device, [
            'release' => $pending['release'] ?? null, 'routerboot' => (bool) ($data['routerboot'] ?? false),
        ])]);
    }

    /** RouterOS : dernière version publiée sur le canal de l'équipement (il interroge les serveurs MikroTik). */
    public function check(Device $device)
    {
        abort_unless($device->plugin === 'mikrotik', 422, "Recherche de mise à jour non prise en charge pour le plug-in {$device->plugin}");
        $job = NetJob::where('device_id', $device->id)->where('type', 'firmware_check')
            ->whereIn('status', ['queued', 'running'])->latest('id')->first();

        return response()->json(['job' => $job ?? Jobs::dispatch('firmware_check', $device, [], false)]);
    }

    /** Pas de mise à jour ni de modification de configuration déjà en file ou en cours sur l'équipement. */
    private function ensureIdle(Device $device): void
    {
        abort_if(Jobs::firmwareJob($device), 409, "Une mise à jour du firmware est déjà en cours sur {$device->name}");
        $busy = NetJob::where('device_id', $device->id)->whereIn('status', ['queued', 'running'])
            ->whereNotIn('type', Jobs::READ_ONLY)->exists();
        abort_if($busy, 409, "Modification de configuration en cours sur {$device->name} : attendre sa fin");
    }

    /** Taille maximale d'un dépôt (limites PHP upload_max_filesize / post_max_size), en octets. */
    private function maxUpload(): int
    {
        $bytes = function (string $v): int {
            $n = (int) $v;

            return match (strtolower(substr(trim($v), -1))) {
                'g' => $n * 1024 ** 3, 'm' => $n * 1024 ** 2, 'k' => $n * 1024, default => $n,
            };
        };

        return min($bytes((string) ini_get('upload_max_filesize')), $bytes((string) ini_get('post_max_size')) ?: PHP_INT_MAX);
    }
}
