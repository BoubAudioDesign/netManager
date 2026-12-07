<script setup>
import { Head, useForm } from '@inertiajs/vue3';
import Button from '../../Components/ui/Button.vue';
import Field from '../../Components/ui/Field.vue';
import ThemeToggle from '../../Components/ThemeToggle.vue';
import { initTheme } from '../../lib/theme';

initTheme(null);
const form = useForm({ email: '', password: '', remember: true });
const submit = () => form.post('/login', { onFinish: () => form.reset('password') });
</script>

<template>
    <Head title="Connexion" />
    <div class="relative grid min-h-screen place-items-center p-4">
        <div class="absolute right-4 top-4"><ThemeToggle /></div>
        <div class="w-full max-w-sm">
            <div class="mb-8 flex flex-col items-center gap-3">
                <img src="/favicon.svg" alt="" class="size-12" />
                <h1 class="text-xl font-semibold">netManager</h1>
                <p class="text-sm text-muted">Administration du réseau</p>
            </div>
            <form class="space-y-4 rounded-xl border border-line bg-surface p-6 shadow-sm" @submit.prevent="submit">
                <Field label="Adresse e-mail" :error="form.errors.email">
                    <input v-model="form.email" type="email" class="nm-input" autocomplete="username" autofocus required />
                </Field>
                <Field label="Mot de passe" :error="form.errors.password">
                    <input v-model="form.password" type="password" class="nm-input" autocomplete="current-password" required />
                </Field>
                <label class="flex items-center gap-2 text-sm text-muted">
                    <input v-model="form.remember" type="checkbox" class="accent-[var(--nm-primary)]" /> Rester connecté
                </label>
                <Button type="submit" variant="primary" class="w-full" :loading="form.processing">Se connecter</Button>
            </form>
            <p class="mt-4 text-center text-xs text-muted">
                © {{ $page.props.app?.year }} {{ $page.props.app?.copyright }} · netManager v{{ $page.props.app?.version }}
            </p>
        </div>
    </div>
</template>
