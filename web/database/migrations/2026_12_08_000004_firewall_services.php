<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /** Services courants (groupes de ports) proposés pour les politiques « limitées » ; modifiables et extensibles. */
    private const SERVICES = [
        ['DNS', 'tcp-udp', '53', 'Résolution de noms'],
        ['DHCP', 'udp', '67-68', 'Attribution d\'adresses'],
        ['NTP', 'udp', '123', 'Heure réseau'],
        ['Ping', 'icmp', '', 'ICMP (ping, traceroute)'],
        ['HTTP', 'tcp', '80', 'Web'],
        ['HTTPS', 'tcp', '443', 'Web sécurisé'],
        ['SSH', 'tcp', '22', 'Administration à distance'],
        ['Telnet', 'tcp', '23', 'Administration (non chiffrée)'],
        ['FTP', 'tcp', '20-21', 'Transfert de fichiers'],
        ['SMTP', 'tcp', '25,465,587', 'Envoi de courriel'],
        ['IMAP', 'tcp', '143,993', 'Courriel'],
        ['POP3', 'tcp', '110,995', 'Courriel'],
        ['SMB', 'tcp', '139,445', 'Partage de fichiers Windows'],
        ['RDP', 'tcp-udp', '3389', 'Bureau à distance'],
        ['VNC', 'tcp', '5900', 'Bureau à distance'],
        ['LDAP', 'tcp', '389,636', 'Annuaire'],
        ['Kerberos', 'tcp-udp', '88', 'Authentification'],
        ['SNMP', 'udp', '161-162', 'Supervision'],
        ['Syslog', 'udp', '514', 'Journaux'],
        ['mDNS', 'udp', '5353', 'Découverte (AirPlay, Chromecast…)'],
        ['Impression', 'tcp', '631,9100', 'IPP / RAW'],
        ['SIP', 'tcp-udp', '5060-5061', 'Téléphonie IP'],
        ['RTSP', 'tcp', '554', 'Flux vidéo / caméras'],
        ['MQTT', 'tcp', '1883,8883', 'Domotique / IoT'],
        ['Winbox', 'tcp', '8291', 'Administration MikroTik'],
        ['OpenVPN', 'udp', '1194', 'VPN'],
        ['WireGuard', 'udp', '51820', 'VPN'],
        ['IPsec', 'udp', '500,4500', 'VPN'],
    ];

    public function up(): void
    {
        Schema::table('firewall_rules', function (Blueprint $t) {
            $t->json('services')->nullable()->after('port_value'); // politique « limitée » : ids de services autorisés
        });
        Schema::table('firewall_port_groups', function (Blueprint $t) {
            $t->string('ports')->default('')->change(); // ICMP : pas de port
        });
        $now = now();
        foreach (self::SERVICES as [$name, $protocol, $ports, $description]) {
            DB::table('firewall_port_groups')->insertOrIgnore([
                'name' => $name, 'protocol' => $protocol, 'ports' => $ports, 'description' => $description,
                'created_at' => $now, 'updated_at' => $now,
            ]);
        }
    }

    public function down(): void
    {
        Schema::table('firewall_rules', function (Blueprint $t) {
            $t->dropColumn('services');
        });
    }
};
