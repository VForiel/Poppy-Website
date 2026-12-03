// Statistiques de visite (backend/stats, page /gestion/statistiques/) : la page est annoncée au serveur quand elle
// est restée visible une seconde, puis le temps passé dessus est envoyé en la quittant. Pas de cookie ni de stockage :
// un jeton tiré au hasard pour cette page seulement. Rien n'est envoyé si le navigateur demande à ne pas être suivi.

type PrivacyNavigator = Navigator & { globalPrivacyControl?: boolean };

const nav = navigator as PrivacyNavigator;
const optedOut = nav.doNotTrack === "1" || nav.globalPrivacyControl === true;

if (!optedOut && "sendBeacon" in navigator && !navigator.webdriver && location.protocol === "https:") {
    const bytes = crypto.getRandomValues(new Uint8Array(12));
    const token = btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_");
    const notFound = document.querySelector("[data-http-status='404']") !== null;

    const post = (fields: Record<string, string>) => {
        const data = new FormData();
        data.append("t", token);
        for (const [key, value] of Object.entries(fields)) data.append(key, value);
        navigator.sendBeacon("/vu/", data);
    };

    let announced = false;
    let visible = 0;
    let since: number | null = null;
    let timer: number | null = null;

    const start = () => {
        if (since !== null) return;
        since = performance.now();
        if (!announced && timer === null) {
            timer = window.setTimeout(() => {
                announced = true;
                post({ h: "1", p: location.pathname, r: document.referrer, c: notFound ? "404" : "200" });
            }, 1000);
        }
    };
    const pause = () => {
        if (since !== null) {
            visible += performance.now() - since;
            since = null;
        }
        if (!announced && timer !== null) {
            clearTimeout(timer);
            timer = null;
        }
    };
    const send = () => {
        if (announced) post({ s: String(Math.round(visible / 1000)) });
    };

    if (document.visibilityState === "visible") start();
    document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "visible") start();
        else {
            pause();
            send();
        }
    });
    addEventListener("pagehide", () => {
        pause();
        send();
    });
    addEventListener("pageshow", (event) => {
        if (event.persisted) start();
    });
}
