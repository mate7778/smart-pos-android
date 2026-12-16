[app]
title = Smart POS XP
package.name = smartposxp
package.domain = org.smartpos.mobile
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,db,ttf
version = 1.0.0
requirements = python3,kivy==2.3.0,pillow,qrcode,pyjnius,sqlite3
orientation = portrait
android.manifest.orientation = fullSensor
fullscreen = 0

android.permissions = CAMERA,INTERNET,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE
android.api = 33
android.minapi = 21
android.ndk = 25b
android.sdk_path = /usr/local/lib/android/sdk
android.accept_sdk_license = True
android.archs = arm64-v8a
android.gradle_dependencies = com.google.mlkit:barcode-scanning:17.2.0
android.enable_androidx = True
p4a.branch = v2024.01.21

[buildozer]
log_level = 2
warn_on_root = 0