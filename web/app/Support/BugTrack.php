<?php

namespace App\Support;

/**
 * Client BugTrack, sans dépendance (PHP 8.1 ou plus, extension curl). Copié du dépôt bugtracker (clients/php).
 *
 *   $bugtrack = new BugTrack('https://bt.exemple.fr', 'rooms', $secret);
 *   $bugtrack->token($id, $nom, $email);      // jeton d'une personne, pour le widget
 *   $bugtrack->report($exception, '1.0.2');   // erreur automatique
 */
final class BugTrack
{
    public function __construct(private string $url, private string $app, #[\SensitiveParameter] private string $secret) {}

    /** Client réglé dans config/netmanager.php ; nul si BugTrack n'est pas raccordé. */
    public static function fromConfig(): ?self
    {
        $c = config('netmanager.bugtrack');

        return $c['url'] && $c['secret'] ? new self($c['url'], $c['app'], $c['secret']) : null;
    }

    /** Jeton de dix minutes. À ne rendre qu'à la personne connectée elle-même. */
    public function token(string|int $id, string $name, ?string $email = null): string
    {
        return $this->sign(['sub' => (string) $id, 'name' => $name, 'email' => $email]);
    }

    /**
     * N'échoue jamais bruyamment : signaler une erreur ne doit pas en provoquer une autre.
     *
     * $details à false : ni message ni valeur, seulement le type de l'erreur et l'endroit du code. Pour une application dont
     * les messages d'erreur peuvent contenir un secret (une erreur SQL de Laravel contient les valeurs de la requête).
     */
    public function report(\Throwable $e, ?string $version = null, array $context = [], bool $details = true): void
    {
        try {
            [$message, $stack] = $details
                ? [$e->getMessage() ?: $e::class, $e->getFile().':'.$e->getLine()."\n".$e->getTraceAsString()]
                : self::place($e);
            $curl = curl_init(rtrim($this->url, '/').'/api/v1/errors');
            curl_setopt_array($curl, [
                CURLOPT_POST => true, CURLOPT_RETURNTRANSFER => true, CURLOPT_CONNECTTIMEOUT => 2, CURLOPT_TIMEOUT => 4,
                CURLOPT_HTTPHEADER => ['Content-Type: application/json', 'Accept: application/json', 'Authorization: Bearer '.$this->sign(['scope' => 'server'])],
                CURLOPT_POSTFIELDS => json_encode([
                    'type' => mb_substr($e::class, 0, 160),
                    'message' => mb_substr($message, 0, 2000),
                    'stack' => mb_substr($stack, 0, 12000),
                    'app_version' => $version,
                    'context' => $context ?: null,
                ], JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE),
            ]);
            curl_exec($curl);
        } catch (\Throwable) {
        }
    }

    /** Endroit de l'erreur : fichiers, lignes et fonctions, rien d'autre. */
    private static function place(\Throwable $e): array
    {
        $frames = [[$e->getFile(), $e->getLine(), '']];
        foreach ($e->getTrace() as $i => $f) {
            $frames[$i][2] = ($f['class'] ?? '').($f['type'] ?? '').$f['function'];
            $frames[] = [$f['file'] ?? '?', $f['line'] ?? 0, ''];
        }
        // Premier passage par le code de l'application, sinon toutes les erreurs SQL se ressembleraient
        $own = array_values(array_filter($frames, fn ($f) => ! in_array(basename($f[0]), ['?', 'index.php', 'artisan'], true)
            && ! str_contains(str_replace('\\', '/', $f[0]), '/vendor/')));
        [$file, , $function] = $own[0] ?? $frames[0];
        $message = 'dans '.basename($file).($function ? ", $function" : '')
            .($e->getCode() ? ' (code '.$e->getCode().')' : '').($e->getPrevious() ? ' (cause : '.$e->getPrevious()::class.')' : '');

        return [$message, implode("\n", [$message, ...array_map(fn ($f) => "$f[0]:$f[1] $f[2]", $frames)])];
    }

    private function sign(array $claims): string
    {
        $b64 = fn (string $raw) => rtrim(strtr(base64_encode($raw), '+/', '-_'), '=');
        $body = $b64('{"typ":"JWT","alg":"HS256"}').'.'.$b64(json_encode($claims + ['app' => $this->app, 'exp' => time() + 600], JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE));

        return $body.'.'.$b64(hash_hmac('sha256', $body, $this->secret, true));
    }
}
