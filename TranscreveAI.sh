#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"

case "${1:-}" in
    --atalho)
        dir="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
        mkdir -p -- "$dir"
        # O campo Exec segue as regras de escape de Desktop Entry.
        path=$(printf '%s' "$PWD/TranscreveAI.sh" | sed 's/[%]/%%/g; s/["$`\\]/\\\\&/g')
        cat > "$dir/transcreveai.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=TranscreveAI
Comment=Transcrever e revisar gravações
Exec=bash "$path"
Icon=$(ls "$PWD/app/ui/assets/icone.png" 2>/dev/null || echo "$PWD/app/ui/icons/brand.svg")
Terminal=false
Categories=AudioVideo;Audio;
DESKTOP
        echo "Procure TranscreveAI no menu de aplicativos."
        exit 0 ;;
    --check) args=(scripts/verify_env.py) ;;
    '') args=(-m app.main) ;;
    *) echo "Uso: bash TranscreveAI.sh [--check | --atalho]" >&2; exit 2 ;;
esac

# O menu de aplicativos pode não carregar o PATH do terminal.
export PATH="$PATH:$HOME/.local/bin"
if command -v uv >/dev/null; then
    exec uv run --locked --extra loopback python "${args[@]}"
elif [[ -x .venv/bin/python ]]; then
    exec .venv/bin/python "${args[@]}"
else
    echo "Instale o uv ou configure a .venv conforme docs/setup.md." >&2
    exit 1
fi
