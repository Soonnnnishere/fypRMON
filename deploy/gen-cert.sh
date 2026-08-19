#!/usr/bin/env bash
# Generate a self-signed TLS cert/key for the RMON backend, with the EC2
# Elastic IP baked in as a Subject Alternative Name (required — iOS validates
# the cert against the host you connect to, and we connect by IP).
#
#   Usage:  bash deploy/gen-cert.sh <ELASTIC_IP> <OUT_DIR>
#   e.g.    bash deploy/gen-cert.sh 3.106.12.34 /opt/rmon/certs
set -euo pipefail

IP="${1:?usage: gen-cert.sh <ELASTIC_IP> <OUT_DIR>}"
OUT="${2:?usage: gen-cert.sh <ELASTIC_IP> <OUT_DIR>}"
mkdir -p "$OUT"

openssl req -x509 -newkey rsa:2048 -nodes \
    -keyout "$OUT/rmon.key" \
    -out "$OUT/rmon.crt" \
    -days 825 \
    -subj "/CN=RMON Backend ($IP)" \
    -addext "subjectAltName=IP:$IP"

chmod 600 "$OUT/rmon.key"
echo "wrote $OUT/rmon.crt and $OUT/rmon.key (SAN: IP:$IP, valid 825 days)"
echo
echo "Fingerprint (for pinning in the iOS app if you choose that route):"
openssl x509 -in "$OUT/rmon.crt" -noout -fingerprint -sha256
