#!/usr/bin/env bash
# sign.sh <mibo.app>: signs the app with the certificate in MACOS_SIGN_P12 (a .p12 in base64) and MACOS_SIGN_PASSWORD,
# on a runner. macOS keeps the folders a person allowed by the app's signature, and an ad hoc one is new in each build.
set -euo pipefail
app="$1"
work="$(mktemp -d)"
keychain="$work/sign.keychain-db"
password="$(openssl rand -hex 16)"
trap 'security delete-keychain "$keychain" 2>/dev/null || true; rm -rf "$work"' EXIT

echo "$MACOS_SIGN_P12" | base64 --decode > "$work/sign.p12"
openssl pkcs12 -in "$work/sign.p12" -passin env:MACOS_SIGN_PASSWORD -nokeys -legacy -out "$work/sign.pem" 2>/dev/null \
  || openssl pkcs12 -in "$work/sign.p12" -passin env:MACOS_SIGN_PASSWORD -nokeys -out "$work/sign.pem"
security create-keychain -p "$password" "$keychain"
security set-keychain-settings "$keychain"
security unlock-keychain -p "$password" "$keychain"
security import "$work/sign.p12" -k "$keychain" -P "$MACOS_SIGN_PASSWORD" -T /usr/bin/codesign
# codesign looks an identity up in the search list alone; deleting the keychain takes it off again.
security list-keychains -d user -s "$keychain" $(security list-keychains -d user | tr -d '"')
security set-key-partition-list -S apple-tool:,apple: -s -k "$password" "$keychain" > /dev/null
# codesign takes an identity only from a trusted chain, and this certificate is its own root.
sudo security add-trusted-cert -d -r trustRoot -p codeSign -k /Library/Keychains/System.keychain "$work/sign.pem"

identity="$(openssl x509 -in "$work/sign.pem" -noout -fingerprint -sha1 | sed 's/.*=//; s/://g')"
# No hardened runtime: it lets an app load only libraries of its own team, and this certificate has none.
codesign --force --deep --keychain "$keychain" --sign "$identity" "$app"
codesign --verify --deep --strict "$app"
codesign --display --requirements - "$app"
