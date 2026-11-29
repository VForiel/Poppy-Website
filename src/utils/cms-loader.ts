// Chargeur des collections : le contenu vient du backend Django (admin sur /gestion/) quand la
// variable CONTENT_API est définie au build, par exemple
//     CONTENT_API=https://philippine.villard.pro/api/content npm run build
// Sans elle (développement local), on lit comme avant les fichiers de src/content.
// Le backend renvoie, pour chaque entrée, le même identifiant et les mêmes données que le chargeur glob :
// les pages n'ont pas à savoir d'où vient le contenu.
import type { Loader } from "astro/loaders";
import { glob } from "astro/loaders";

interface Entry {
    id: string;
    data: Record<string, unknown>;
    body: string | null;
}

export function cms(collection: string, pattern: string): Loader {
    const api = process.env.CONTENT_API?.replace(/\/$/, "");
    if (!api) return glob({ pattern, base: `./src/content/${collection}` });

    return {
        name: "django-cms",
        async load({ store, parseData, renderMarkdown, generateDigest, logger }) {
            const url = `${api}/${collection}/`;
            const response = await fetch(url);
            if (!response.ok) throw new Error(`${url} : HTTP ${response.status}`);
            const entries = (await response.json()) as Entry[];

            store.clear();
            for (const { id, data, body } of entries) {
                const parsed = await parseData({ id, data });
                const digest = generateDigest({ data, body });
                if (body === null) {
                    store.set({ id, data: parsed, digest });
                } else {
                    store.set({ id, data: parsed, body, digest, rendered: await renderMarkdown(body) });
                }
            }
            logger.info(`${entries.length} entrées depuis ${url}`);
        },
    };
}
