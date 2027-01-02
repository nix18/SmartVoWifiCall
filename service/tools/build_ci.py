"""CI build: mirrors service/tools/build.py with env-driven toolchain paths (Linux runners)."""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO = ROOT.parent
ENGINE_DIR = REPO / 'engine'
ENGINE_OUT = ENGINE_DIR / 'build/vowifi-engine-arm64'
SDK = pathlib.Path(os.environ.get('ANDROID_HOME', '/usr/local/lib/android/sdk'))
BT = SDK / 'build-tools/37.0.0'
JAVA_HOME = pathlib.Path(os.environ['JAVA_HOME'])
JAVA = JAVA_HOME / 'bin'
GRADLE = shutil.which('gradle') or 'gradle'
OUT = ROOT / 'dist'
OUT.mkdir(parents=True, exist_ok=True)


def run(args, env=None, cwd=ROOT):
    subprocess.run([str(x) for x in args], check=True, cwd=cwd, env=env)


key = ROOT / 'local-signing.p12'
if not key.exists():
    run([JAVA / 'keytool', '-genkeypair', '-keystore', key, '-storetype', 'PKCS12',
         '-storepass', 'local-development', '-keypass', 'local-development',
         '-alias', 'smartvowificall', '-keyalg', 'RSA', '-keysize', '3072',
         '-validity', '10000', '-dname', 'CN=SmartVoWifiCall Local Development'])

env = os.environ.copy()
env['JAVA_HOME'] = str(JAVA_HOME)
env['ANDROID_HOME'] = str(SDK)
run([GRADLE, '-p', ROOT, ':app:assembleRelease', '--console=plain', '--no-daemon'], env=env)

gradle_apk = ROOT / 'app/build/outputs/apk/release/app-release.apk'
if not gradle_apk.exists():
    raise RuntimeError(f'Expected Gradle release APK at {gradle_apk}')
shutil.copy2(gradle_apk, OUT / 'SmartVoWifiCall.apk')
run([JAVA / 'java', '-jar', BT / 'lib/apksigner.jar', 'verify', '--verbose', OUT / 'SmartVoWifiCall.apk'])

go_env = os.environ.copy()
go_env['CGO_ENABLED'] = '0'
go_env['GOOS'] = 'linux'
go_env['GOARCH'] = 'arm64'
source_hash = hashlib.sha256()
for source_file in sorted(ENGINE_DIR.rglob('*.go')):
    source_hash.update(source_file.relative_to(ENGINE_DIR).as_posix().encode())
    source_hash.update(source_file.read_bytes())
flags = '-s -w -X github.com/YubaiNya/SmartVoWifiCall/engine/internal/diag.SourceDigest=' + source_hash.hexdigest()
ENGINE_OUT.parent.mkdir(parents=True, exist_ok=True)
run(['go', 'build', '-trimpath', '-ldflags=' + flags, '-o', ENGINE_OUT, './cmd/vowifi-engine'], env=go_env, cwd=ENGINE_DIR)
if not ENGINE_OUT.exists():
    raise RuntimeError(f'Expected native Go engine binary at {ENGINE_OUT}')
shutil.copy2(ENGINE_OUT, OUT / 'vowifi-engine-arm64')

mihomo_meta = json.loads((ROOT / 'deps/mihomo.source.json').read_text())
mihomo_path = ROOT / 'deps' / mihomo_meta['artifact']
mihomo_bytes = mihomo_path.read_bytes()
if hashlib.sha256(mihomo_bytes).hexdigest() != mihomo_meta['sha256'] or len(mihomo_bytes) != mihomo_meta['size']:
    raise RuntimeError('Bundled mihomo binary does not match pinned artifact')

module = ROOT / 'module'
with zipfile.ZipFile(OUT / 'SmartVoWifiCall-module.zip', 'w', zipfile.ZIP_DEFLATED) as z:
    for p in sorted(module.rglob('*')):
        if p.is_file():
            z.write(p, p.relative_to(module).as_posix())
    z.write(OUT / 'SmartVoWifiCall.apk', 'system/priv-app/SmartVoWifiCall/SmartVoWifiCall.apk')
    z.write(ENGINE_OUT, 'bin/vowifi-engine-arm64')
    z.write(mihomo_path, 'bin/mihomo-arm64')

hashes = {name: hashlib.sha256((OUT / name).read_bytes()).hexdigest()
          for name in ['SmartVoWifiCall.apk', 'vowifi-engine-arm64', 'SmartVoWifiCall-module.zip']}
(OUT / 'SHA256.json').write_text(json.dumps(hashes, indent=2) + '\n')
print(json.dumps(hashes, indent=2))
