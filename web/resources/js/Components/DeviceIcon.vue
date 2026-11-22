<script setup>
import { computed } from 'vue';
import { Box, Router, Server, Wifi } from 'lucide-vue-next';

const props = defineProps({ role: { type: String, default: 'other' }, size: { type: String, default: 'md' } });
const icon = computed(() => ({ router: Router, switch: Server, ap: Wifi })[props.role] || Box);
</script>

<template>
    <span :class="['grid shrink-0 place-items-center rounded-lg bg-primary-soft text-primary', size === 'lg' ? 'size-12' : size === 'sm' ? 'size-7' : 'size-9']">
        <component :is="icon" :class="size === 'lg' ? 'size-6' : size === 'sm' ? 'size-4' : 'size-[18px]'" />
    </span>
</template>
