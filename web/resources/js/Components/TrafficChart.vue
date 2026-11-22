<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { isDark, token } from '../lib/theme';
import { bps } from '../lib/format';

echarts.use([LineChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer]);

const props = defineProps({ points: { type: Array, required: true } }); // [[iso, rx, tx]]
const el = ref(null);
let chart = null;
let observer = null;

function render() {
    if (!chart) return;
    const fg = token('muted');
    const line = token('line');
    const series = (name, idx, color) => ({
        name, type: 'line', showSymbol: false, smooth: true,
        lineStyle: { width: 2, color },
        areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: color + '55' }, { offset: 1, color: color + '05' },
        ]) },
        data: props.points.map((p) => [p[0], p[idx]]),
    });
    chart.setOption({
        animation: false,
        grid: { left: 8, right: 8, top: 28, bottom: 4, containLabel: true },
        legend: { top: 0, right: 0, textStyle: { color: fg }, icon: 'roundRect', itemWidth: 10, itemHeight: 4 },
        tooltip: {
            trigger: 'axis',
            backgroundColor: token('surface'), borderColor: line, textStyle: { color: token('fg') },
            valueFormatter: (v) => bps(v),
        },
        xAxis: { type: 'time', axisLine: { lineStyle: { color: line } }, axisLabel: { color: fg }, splitLine: { show: false } },
        yAxis: { type: 'value', axisLabel: { color: fg, formatter: (v) => bps(v) }, splitLine: { lineStyle: { color: line } } },
        series: [series('Téléchargement', 1, '#3b82f6'), series('Envoi', 2, '#22c55e')],
    }, true);
}

onMounted(() => {
    chart = echarts.init(el.value);
    render();
    observer = new ResizeObserver(() => chart?.resize());
    observer.observe(el.value);
});
onBeforeUnmount(() => {
    observer?.disconnect();
    chart?.dispose();
});
watch([() => props.points, isDark], render);
</script>

<template>
    <div ref="el" class="h-64 w-full" />
</template>
