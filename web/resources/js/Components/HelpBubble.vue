<script setup>
import { isDark } from '../lib/theme';

// Bulle « Aide et suggestions » : élément web servi par BugTrack. S'il ne répond pas, la bulle n'apparaît pas.
const props = defineProps({ url: { type: String, required: true }, version: { type: String, default: '' } });

const src = `${props.url}/widget.js`;
if (!document.querySelector(`script[src="${src}"]`)) {
    const script = document.createElement('script');
    script.src = src;
    document.head.append(script);
}
</script>

<template>
    <!-- z-25 : sous les panneaux latéraux, les fenêtres et les notifications, dont elle couvrirait les boutons -->
    <bugtrack-widget class="help-bubble" size="small" token-url="/bugtrack/token" :app-version="version" :theme="isDark ? 'dark' : 'light'" capture-errors />
</template>
