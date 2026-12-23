<script setup>
import { computed, ref, watch } from 'vue';
import { Link, router, usePage } from '@inertiajs/vue3';
import {
    Activity, HardDriveDownload, Laptop, Layers, LayoutDashboard, LogOut, Menu, Network, Router, ScrollText, Server, Settings, ShieldCheck, BrickWall, Wifi,
} from 'lucide-vue-next';
import ThemeToggle from '../Components/ThemeToggle.vue';
import HelpBubble from '../Components/HelpBubble.vue';
import ChartColors from '../Components/ChartColors.vue';
import { initColors } from '../lib/colors';
import { useEscape } from '../lib/escape';
import Toasts from '../Components/Toasts.vue';
import JobProgress from '../Components/JobProgress.vue';
import { initTheme } from '../lib/theme';
import { toastFlash } from '../lib/toasts';

const page = usePage();
const user = computed(() => page.props.auth?.user);
const pending = computed(() => page.props.badges?.pending || 0);
const mobileOpen = ref(false);
useEscape(() => mobileOpen.value, () => (mobileOpen.value = false));

initTheme(user.value?.theme);
initColors(user.value?.chart_colors);

const nav = computed(() => [
    { href: '/', label: 'Tableau de bord', icon: LayoutDashboard },
    { href: '/topology', label: 'Topologie', icon: Network },
    { href: '/traffic', label: 'Trafic', icon: Activity },
    { href: '/devices', label: 'Équipements', icon: Server, badge: pending.value },
    { href: '/clients', label: 'Clients', icon: Laptop },
    { href: '/wifi', label: 'Wifi', icon: Wifi },
    { href: '/vlans', label: 'VLAN', icon: Layers },
    { href: '/access', label: 'Authentification réseau', icon: ShieldCheck },
    { href: '/firewall', label: 'Pare-feu', icon: BrickWall },
    { href: '/router', label: 'Routeur', icon: Router },
    { href: '/firmware', label: 'Firmware', icon: HardDriveDownload },
    { href: '/journal', label: 'Journal', icon: ScrollText },
    ...(user.value?.role === 'admin' ? [{ href: '/settings', label: 'Paramètres', icon: Settings }] : []),
]);

function isActive(href) {
    const url = page.url.split('?')[0];
    return href === '/' ? url === '/' : url === href || url.startsWith(href + '/');
}

const current = computed(() => nav.value.find((n) => isActive(n.href)));

watch(() => page.props.flash?.id, () => toastFlash(page.props.flash), { immediate: true });

router.on('navigate', () => (mobileOpen.value = false));

const initials = computed(() =>
    (user.value?.name || '?').split(' ').map((p) => p[0]).slice(0, 2).join('').toUpperCase(),
);
</script>

<template>
    <div class="min-h-screen">
        <!-- Barre latérale (rail d'icônes, à la UniFi) -->
        <aside
            :class="[
                'fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-line bg-surface transition-transform md:w-16 md:translate-x-0',
                mobileOpen ? 'translate-x-0' : '-translate-x-full',
            ]"
        >
            <Link href="/" class="flex h-14 items-center gap-2.5 px-4 md:justify-center md:px-0">
                <img src="/favicon.svg" alt="" class="size-8" />
                <span class="font-semibold md:hidden">netManager</span>
            </Link>
            <nav class="flex flex-1 flex-col gap-1 px-3 py-2 md:px-2">
                <Link
                    v-for="item in nav"
                    :key="item.href"
                    :href="item.href"
                    :title="item.label"
                    :class="[
                        'group relative flex h-10 items-center gap-3 rounded-lg px-3 text-sm transition md:justify-center md:px-0',
                        isActive(item.href) ? 'bg-primary-soft text-primary' : 'text-muted hover:bg-hover hover:text-fg',
                    ]"
                >
                    <component :is="item.icon" class="size-5 shrink-0" />
                    <span class="md:hidden">{{ item.label }}</span>
                    <span v-if="item.badge" class="ml-auto grid min-w-4 place-items-center rounded-full bg-primary px-1 text-[10px] font-semibold leading-4 text-white md:absolute md:right-1 md:top-1 md:ml-0">
                        {{ item.badge }}
                    </span>
                    <span class="pointer-events-none absolute left-full ml-3 hidden whitespace-nowrap rounded-md bg-fg px-2 py-1 text-xs text-surface opacity-0 shadow-lg transition group-hover:opacity-100 md:block">
                        {{ item.label }}
                    </span>
                </Link>
            </nav>
        </aside>
        <div v-if="mobileOpen" class="fixed inset-0 z-30 bg-black/30 md:hidden" @click="mobileOpen = false" />

        <!-- Contenu -->
        <div class="md:pl-16">
            <header class="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-surface/85 px-4 backdrop-blur md:px-6">
                <button class="rounded-lg p-1.5 text-muted hover:bg-hover md:hidden" aria-label="Menu" @click="mobileOpen = true">
                    <Menu class="size-5" />
                </button>
                <h1 class="flex-1 truncate text-[15px] font-semibold">{{ current?.label || 'netManager' }}</h1>
                <ChartColors />
                <ThemeToggle />
                <div class="flex items-center gap-2 pl-1">
                    <span class="grid size-8 place-items-center rounded-full bg-primary-soft text-xs font-semibold text-primary" :title="user?.email">
                        {{ initials }}
                    </span>
                    <Link href="/logout" method="post" as="button" class="rounded-lg p-1.5 text-muted hover:bg-hover hover:text-fg" title="Se déconnecter">
                        <LogOut class="size-[18px]" />
                    </Link>
                </div>
            </header>
            <main class="mx-auto max-w-[1600px] p-4 md:p-6">
                <slot />
            </main>
            <footer :class="{ 'pr-14 md:pr-14': page.props.app?.bugtrack }" class="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-3 text-xs text-muted md:px-6">
                <span>© {{ page.props.app?.year }} {{ page.props.app?.copyright }} — tous droits réservés</span>
                <span class="tabular-nums" title="Version de netManager">netManager v{{ page.props.app?.version }}</span>
            </footer>
        </div>
        <HelpBubble v-if="page.props.app?.bugtrack" :key="user?.id" :url="page.props.app.bugtrack" :version="page.props.app.version" />
        <JobProgress />
        <Toasts />
    </div>
</template>
