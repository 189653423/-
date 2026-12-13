#!/usr/bin/env bash
set -euo pipefail
cd "$1"
umask 077
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj '/CN=iDroid ephemeral test CA' -addext 'basicConstraints=critical,CA:TRUE' -addext 'keyUsage=critical,keyCertSign,cRLSign' -keyout ca.key -out ca.pem
openssl req -new -newkey rsa:2048 -nodes -subj '/CN=127.0.0.1' -keyout leaf.key -out leaf.csr
cat > leaf.ext <<'EOF'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=IP:127.0.0.1
EOF
openssl x509 -req -in leaf.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 2 -sha256 -extfile leaf.ext -out leaf.pem
openssl x509 -in ca.pem -outform DER -out ca.der
openssl verify -CAfile ca.pem -verify_ip 127.0.0.1 leaf.pem
