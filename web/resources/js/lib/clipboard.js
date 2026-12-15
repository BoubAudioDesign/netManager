/**
 * Copie un texte dans le presse-papiers. L'API moderne (navigator.clipboard) n'existe qu'en contexte sécurisé
 * (HTTPS ou localhost) : netManager étant servi en HTTP, repli sur une zone de texte temporaire et
 * document.execCommand('copy'). Renvoie true si la copie a réussi.
 */
export async function copyText(text) {
    if (window.isSecureContext && navigator.clipboard?.writeText) {
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch {
            /* refusé : repli ci-dessous */
        }
    }
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.cssText = 'position:fixed;top:0;left:0;opacity:0;pointer-events:none';
    // dans la boîte de dialogue ouverte s'il y en a une (le piège à focus d'une fenêtre peut empêcher la sélection ailleurs)
    (document.activeElement?.closest('[role="dialog"], .fixed') || document.body).appendChild(area);
    area.focus();
    area.select();
    area.setSelectionRange(0, text.length);
    let ok = false;
    try {
        ok = document.execCommand('copy');
    } catch {
        ok = false;
    }
    area.remove();
    return ok;
}
