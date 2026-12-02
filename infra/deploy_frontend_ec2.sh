#!/usr/bin/env bash
set -euo pipefail

# Script de despliegue para EC2 FRONTEND (React + Vite + Tailwind + Node/Nginx)
# Uso:
#   API_URL=https://tu-api-gateway.execute-api.us-east-1.amazonaws.com/prod/api \
#   S3_STATIC_URL=https://tu-bucket-petcare.s3.amazonaws.com \
#   bash infra/deploy_frontend_ec2.sh

PROJECT_PATH=$(pwd)
FRONTEND_DIR="$PROJECT_PATH/frontend"
API_URL=${API_URL:?"Debes definir API_URL apuntando al API Gateway o EC2 Backend (ej. http://IP_BACKEND/api)"}
S3_STATIC_URL=${S3_STATIC_URL:-""}
BACKEND_URL=${BACKEND_URL:-""}

sudo apt-get update
sudo apt-get install -y curl nginx
if ! command -v node > /dev/null 2>&1; then
    curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
    sudo apt-get install -y nodejs
fi

cd "$FRONTEND_DIR"
cat << ENVEOF > "$FRONTEND_DIR/.env.production"
VITE_API_URL=$API_URL
VITE_S3_STATIC_URL=$S3_STATIC_URL
VITE_BACKEND_URL=$BACKEND_URL
ENVEOF

npm ci
npm run build

sudo rm -rf /var/www/petcare-frontend
sudo mkdir -p /var/www/petcare-frontend
sudo cp -r "$FRONTEND_DIR/dist/"* /var/www/petcare-frontend/

sudo tee /etc/nginx/sites-available/petcare-frontend > /dev/null << 'NGXEOF'
server {
    listen 80;
    server_name _;
    server_tokens off;

    root /var/www/petcare-frontend;
    index index.html;

    add_header X-Frame-Options "DENY" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;
    add_header Permissions-Policy "camera=(self), microphone=(), geolocation=(), payment=(self), usb=()" always;
    add_header Cross-Origin-Opener-Policy "same-origin" always;

    # Entrada principal y rutas selladas con hash SHA-256 (/s/<32-hex>)
    location = / {
        try_files /index.html =404;
    }

    location ~ "^/s/[a-f0-9]{32}$" {
        try_files /index.html =404;
    }

    # Recursos estáticos compilados (JS/CSS/SVG); cualquier ruta inventada responde HTTP 404 real con vista React 404
    location / {
        try_files $uri =404;
    }

    error_page 404 /index.html;
}
NGXEOF

sudo rm -f /etc/nginx/sites-enabled/default
sudo ln -sf /etc/nginx/sites-available/petcare-frontend /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx

echo "===================================================="
echo "FRONTEND DESACOPLADO ACTIVO EN EL PUERTO 80 (CON 404 ESTRICTO + HASH)"
echo "===================================================="
