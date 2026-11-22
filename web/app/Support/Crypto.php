<?php

namespace App\Support;

use RuntimeException;

/**
 * Chiffrement des secrets, compatible avec PyNaCl SecretBox côté moteur Python.
 * Format : base64(nonce[24] || ciphertext).
 */
class Crypto
{
    private static function key(): string
    {
        $key = base64_decode((string) config('netmanager.secret_key'), true);
        if ($key === false || strlen($key) !== SODIUM_CRYPTO_SECRETBOX_KEYBYTES) {
            throw new RuntimeException('NM_SECRET_KEY absente ou invalide (32 octets en base64 attendus).');
        }

        return $key;
    }

    public static function encrypt(?string $plain): ?string
    {
        if ($plain === null || $plain === '') {
            return null;
        }
        $nonce = random_bytes(SODIUM_CRYPTO_SECRETBOX_NONCEBYTES);

        return base64_encode($nonce.sodium_crypto_secretbox($plain, $nonce, self::key()));
    }

    public static function decrypt(?string $token): ?string
    {
        if (! $token) {
            return null;
        }
        $raw = base64_decode($token, true);
        $plain = sodium_crypto_secretbox_open(
            substr($raw, SODIUM_CRYPTO_SECRETBOX_NONCEBYTES),
            substr($raw, 0, SODIUM_CRYPTO_SECRETBOX_NONCEBYTES),
            self::key()
        );

        return $plain === false ? null : $plain;
    }
}
