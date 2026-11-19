#!/usr/bin/env bash
# Gate 3 da constituição: nenhuma credencial no que vai ser entregue.
# Roda sem git. legado/ e .venv/ ficam fora da entrega e da varredura; .env é local e esperado ter segredos.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v gitleaks >/dev/null || { echo "instale: brew install gitleaks"; exit 2; }
cfg="$(mktemp)"
cat > "$cfg" <<'EOF'
[extend]
useDefault = true
[allowlist]
paths = ['''^\.venv/''', '''^legado/''', '''^\.env$''', '''\.pytest_cache''', '''__pycache__''']
EOF
gitleaks detect --no-git --source . --redact --config "$cfg" --no-banner
