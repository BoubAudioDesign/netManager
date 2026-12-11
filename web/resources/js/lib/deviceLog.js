/** Ouvre le journal en direct d'un équipement dans une fenêtre à part (une fenêtre par équipement). */
export function openDeviceLog(device) {
    const w = window.open(`/devices/${device.id}/log`, `nm-log-${device.id}`, 'width=1100,height=720');
    w?.focus();
}

/** L'équipement propose-t-il le journal en temps réel (capacité « log » de son plug-in) ? */
export const hasLiveLog = (device) => Array.isArray(device?.capabilities) && device.capabilities.includes('log');
