"""Compile and sign SRASTI's Android WebView companion APK (downloads/srasti.apk)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from srasti.config import DEFAULT_SETTINGS, get_lan_ip  # noqa: E402

ANDROID_BASE = Path(r"C:\Users\Aryan\Android")
JDK_DIR = ANDROID_BASE / "jdk17"
SDK_DIR = ANDROID_BASE / "Sdk"
BUILD_TOOLS_VER = "34.0.0"
PLATFORM_VER = "android-34"

PROJ_DIR = ROOT / "mobile_android"
OUT_APK = ROOT / "downloads" / "srasti.apk"
KEYSTORE = ANDROID_BASE / "srasti-signing.jks"


def _tool_env() -> dict[str, str]:
    env = os.environ.copy()
    env["JAVA_HOME"] = str(JDK_DIR)
    env["ANDROID_HOME"] = str(SDK_DIR)
    env["ANDROID_SDK_ROOT"] = str(SDK_DIR)
    env["PATH"] = f"{JDK_DIR / 'bin'};{SDK_DIR / 'cmdline-tools' / 'latest' / 'bin'};{env.get('PATH', '')}"
    return env


def ensure_sdk_packages(env: dict[str, str]) -> tuple[Path, Path]:
    bt_dir = SDK_DIR / "build-tools" / BUILD_TOOLS_VER
    plat_jar = SDK_DIR / "platforms" / PLATFORM_VER / "android.jar"
    if bt_dir.exists() and plat_jar.exists():
        return bt_dir, plat_jar

    sdkmanager = SDK_DIR / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat"
    if not sdkmanager.exists():
        raise FileNotFoundError(f"Missing sdkmanager at {sdkmanager}")

    print("Accepting Android SDK licenses...", flush=True)
    yes_input = ("y\n" * 20).encode("ascii")
    subprocess.run([str(sdkmanager), "--licenses"], input=yes_input, env=env, check=False)

    print(f"Installing platforms;{PLATFORM_VER} and build-tools;{BUILD_TOOLS_VER}...", flush=True)
    subprocess.run(
        [str(sdkmanager), f"platforms;{PLATFORM_VER}", f"build-tools;{BUILD_TOOLS_VER}"],
        input=yes_input,
        env=env,
        check=True,
    )
    if not bt_dir.exists() or not plat_jar.exists():
        raise RuntimeError("Failed to install required Android SDK packages.")
    return bt_dir, plat_jar


def generate_icons() -> None:
    src_icon = ROOT / "assets" / "srasti.png"
    res_dir = PROJ_DIR / "res"
    sizes = {
        "mipmap-mdpi": 48,
        "mipmap-hdpi": 72,
        "mipmap-xhdpi": 96,
        "mipmap-xxhdpi": 144,
        "mipmap-xxxhdpi": 192,
    }
    with Image.open(src_icon).convert("RGBA") as img:
        for folder, px in sizes.items():
            out_dir = res_dir / folder
            out_dir.mkdir(parents=True, exist_ok=True)
            img.resize((px, px), Image.Resampling.LANCZOS).save(out_dir / "ic_launcher.png")


def write_build_config() -> str:
    lan_ip = get_lan_ip()
    port = DEFAULT_SETTINGS["server_port"]
    default_url = f"http://{lan_ip}:{port}"
    bc_path = PROJ_DIR / "src" / "com" / "srasti" / "mobile" / "BuildConfig.java"
    bc_path.write_text(
        "package com.srasti.mobile;\n\n"
        "public final class BuildConfig {\n"
        f'    public static final String DEFAULT_SERVER_URL = "{default_url}";\n'
        "}\n",
        encoding="utf-8",
    )
    return default_url


def ensure_keystore(env: dict[str, str]) -> Path:
    if KEYSTORE.exists():
        return KEYSTORE
    keytool = JDK_DIR / "bin" / "keytool.exe"
    subprocess.run(
        [
            str(keytool),
            "-genkeypair",
            "-v",
            "-keystore",
            str(KEYSTORE),
            "-storepass",
            "srasti123",
            "-keypass",
            "srasti123",
            "-alias",
            "srasti",
            "-keyalg",
            "RSA",
            "-keysize",
            "2048",
            "-validity",
            "10000",
            "-dname",
            "CN=SRASTI Mobile,O=SRASTI,C=IN",
        ],
        env=env,
        check=True,
    )
    return KEYSTORE


def build_apk() -> Path:
    env = _tool_env()
    bt_dir, plat_jar = ensure_sdk_packages(env)
    generate_icons()
    default_url = write_build_config()
    print(f"Building APK with default laptop URL: {default_url}", flush=True)

    build_dir = PROJ_DIR / "build"
    if build_dir.exists():
        shutil.rmtree(build_dir)
    gen_dir = build_dir / "gen"
    cls_dir = build_dir / "classes"
    dex_dir = build_dir / "dex"
    for d in (gen_dir, cls_dir, dex_dir):
        d.mkdir(parents=True, exist_ok=True)

    aapt2 = bt_dir / "aapt2.exe"
    d8 = bt_dir / "d8.bat"
    zipalign = bt_dir / "zipalign.exe"
    apksigner = bt_dir / "apksigner.bat"
    javac = JDK_DIR / "bin" / "javac.exe"

    res_zip = build_dir / "compiled_res.zip"
    unaligned_apk = build_dir / "unaligned.apk"
    aligned_apk = build_dir / "aligned.apk"

    subprocess.run(
        [str(aapt2), "compile", "--dir", str(PROJ_DIR / "res"), "-o", str(res_zip)],
        env=env,
        check=True,
    )
    assets_dir = PROJ_DIR / "assets"
    link_cmd = [
        str(aapt2),
        "link",
        "--manifest",
        str(PROJ_DIR / "AndroidManifest.xml"),
        "-I",
        str(plat_jar),
        "-o",
        str(unaligned_apk),
        "--java",
        str(gen_dir),
        "--auto-add-overlay",
    ]
    if assets_dir.exists():
        link_cmd.extend(["-A", str(assets_dir)])
    link_cmd.append(str(res_zip))
    subprocess.run(link_cmd, env=env, check=True)

    java_files = [str(p) for p in (PROJ_DIR / "src").rglob("*.java")] + [str(p) for p in gen_dir.rglob("*.java")]
    subprocess.run(
        [
            str(javac),
            "-encoding",
            "UTF-8",
            "--release",
            "11",
            "-cp",
            str(plat_jar),
            "-d",
            str(cls_dir),
            *java_files,
        ],
        env=env,
        check=True,
    )

    class_files = [str(p) for p in cls_dir.rglob("*.class")]
    subprocess.run(
        [str(d8), "--min-api", "24", "--lib", str(plat_jar), "--output", str(dex_dir), *class_files],
        env=env,
        check=True,
    )

    dex_file = dex_dir / "classes.dex"
    with zipfile.ZipFile(unaligned_apk, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(dex_file, "classes.dex")

    subprocess.run(
        [str(zipalign), "-f", "-p", "4", str(unaligned_apk), str(aligned_apk)],
        env=env,
        check=True,
    )

    ks = ensure_keystore(env)
    OUT_APK.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            str(apksigner),
            "sign",
            "--ks",
            str(ks),
            "--ks-pass",
            "pass:srasti123",
            "--key-pass",
            "pass:srasti123",
            "--ks-key-alias",
            "srasti",
            "--out",
            str(OUT_APK),
            str(aligned_apk),
        ],
        env=env,
        check=True,
    )
    subprocess.run([str(apksigner), "verify", "--print-certs", str(OUT_APK)], env=env, check=True)
    shutil.copy2(OUT_APK, ROOT / "srasti.apk")
    print(f"APK built successfully: {OUT_APK} ({OUT_APK.stat().st_size} bytes)", flush=True)
    return OUT_APK


if __name__ == "__main__":
    build_apk()
