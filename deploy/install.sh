#!/bin/bash
# Installation sur VPS1, lancée par ~/deploy/deploy.sh depuis le clone ~/Poppy-Website (branche déjà à jour) :
#   bash deploy/install.sh backend   reconstruit et relance Django et Caddy
#   bash deploy/install.sh site      reçoit sur l'entrée standard le site construit (tar.gz de dist/)
#                                    et le met en ligne d'un coup (lien www/current)
set -euo pipefail
cd "$(dirname "$0")/.."

case "${1:-}" in
    backend)
        test -f .env || { echo ".env manquant (voir backend/.env.example)" >&2; exit 1; }
        mkdir -p www/releases
        docker compose up -d --build --remove-orphans
        # Le Caddyfile est monté seul : git le remplace par un nouveau fichier, Caddy doit être relancé pour le voir
        docker compose restart web
        docker builder prune -f >/dev/null
        ;;
    site)
        release="www/releases/$(date +%Y%m%d-%H%M%S)"
        mkdir -p "$release"
        tar -xz --no-same-owner --no-same-permissions -C "$release"
        test -f "$release/index.html" || { echo "archive incomplète" >&2; rm -rf "$release"; exit 1; }
        chmod -R a+rX "$release"
        ln -sfn "releases/$(basename "$release")" www/current.new
        mv -T www/current.new www/current
        # On garde les 3 dernières versions pour revenir en arrière à la main (ln -sfn releases/<…> www/current)
        ls -1d www/releases/* | head -n -3 | xargs -r rm -rf
        echo "en ligne : $release"
        ;;
    *)
        echo "usage : install.sh backend|site" >&2
        exit 2
        ;;
esac
