#!/usr/bin/env python3
"""
آماده‌سازی پروژه‌ی iOS قضاشمار (بعد از `flutter create --platforms=ios`).

این اسکریپت idempotent است (چندبار اجرا شود مشکلی ایجاد نمی‌کند) و فقط تنظیمات لازم را اعمال می‌کند:
  * Bundle Identifier  -> ir.qazashomar.app  (همه‌ی Configurationها)
  * حداقل iOS          -> 13.0 (یا بالاترین مقدار موردنیاز خودِ Flutter)
  * فقط iPhone و فقط حالت عمودی
  * Info.plist: نام نمایشی، File Sharing (برای دیدن بکاپ‌ها در Files)
  * Podfile: platform :ios (فقط اگر وجود داشته باشد؛ در Flutter 3.44 ممکن است نباشد)
  * AppDelegate.swift: delegate اعلان‌ها (نمایش اعلان وقتی برنامه باز است)

استفاده:  python3 scripts/ios_prepare.py [ریشه‌ی پروژه]
"""
import pathlib
import plistlib
import re
import sys

ROOT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else '.').resolve()
IOS = ROOT / 'ios'

BUNDLE_ID = 'ir.qazashomar.app'
DISPLAY_NAME = 'قضاشمار'
MIN_IOS = (13, 0)

errors = []
warnings = []


def ver_tuple(v: str):
    parts = [int(x) for x in v.split('.') if x.isdigit()]
    while len(parts) < 2:
        parts.append(0)
    return tuple(parts[:2])


def ver_str(t):
    return f'{t[0]}.{t[1]}'


def read(p: pathlib.Path) -> str:
    return p.read_text(encoding='utf-8')


def write(p: pathlib.Path, s: str):
    p.write_text(s, encoding='utf-8')


# ---------------------------------------------------------------- pbxproj
def patch_pbxproj() -> tuple:
    p = IOS / 'Runner.xcodeproj' / 'project.pbxproj'
    if not p.exists():
        errors.append(f'فایل پیدا نشد: {p}')
        return MIN_IOS
    s = read(p)

    # حداقل iOS: بیشینه‌ی (13.0 ، مقدار پیش‌فرض خودِ Flutter)
    found = [ver_tuple(v) for v in re.findall(r'IPHONEOS_DEPLOYMENT_TARGET = ([0-9.]+);', s)]
    target = max([MIN_IOS] + found)
    s = re.sub(r'IPHONEOS_DEPLOYMENT_TARGET = [0-9.]+;',
               f'IPHONEOS_DEPLOYMENT_TARGET = {ver_str(target)};', s)

    # Bundle Identifier
    def bid(m):
        val = m.group(2)
        new = BUNDLE_ID + ('.RunnerTests' if 'RunnerTests' in val else '')
        return f'{m.group(1)}{new};'
    s, n = re.subn(r'(PRODUCT_BUNDLE_IDENTIFIER = )"?([^;"]+)"?;', bid, s)
    if n == 0:
        errors.append('PRODUCT_BUNDLE_IDENTIFIER در project.pbxproj پیدا نشد.')

    # فقط iPhone
    s = re.sub(r'TARGETED_DEVICE_FAMILY = "?[0-9,]+"?;', 'TARGETED_DEVICE_FAMILY = 1;', s)

    write(p, s)
    ids = sorted(set(re.findall(r'PRODUCT_BUNDLE_IDENTIFIER = ([^;]+);', s)))
    print(f'[pbxproj] bundle ids: {ids} | iOS target: {ver_str(target)}')
    return target


# ---------------------------------------------------------------- Podfile
def patch_podfile(target):
    p = IOS / 'Podfile'
    if not p.exists():
        # Flutter 3.44+ به‌صورت پیش‌فرض از Swift Package Manager استفاده می‌کند و
        # `flutter create` دیگر Podfile نمی‌سازد. اگر پلاگینی به CocoaPods نیاز داشته باشد،
        # خودِ `flutter build ios` بعداً Podfile را می‌سازد. پس نبودنش خطا نیست.
        print('[Podfile] وجود ندارد (SwiftPM پیش‌فرض Flutter 3.44) - رد شد.')
        return
    s = read(p)
    line = f"platform :ios, '{ver_str(target)}'"
    if re.search(r'^\s*#?\s*platform\s+:ios\b.*$', s, flags=re.M):
        s = re.sub(r'^\s*#?\s*platform\s+:ios\b.*$', line, s, count=1, flags=re.M)
    else:
        s = line + '\n' + s
    write(p, s)
    print(f'[Podfile] {line}')


# ---------------------------------------------------------------- Info.plist
def patch_info_plist():
    p = IOS / 'Runner' / 'Info.plist'
    if not p.exists():
        errors.append(f'فایل پیدا نشد: {p}')
        return
    with open(p, 'rb') as f:
        d = plistlib.load(f)

    d['CFBundleDisplayName'] = DISPLAY_NAME
    # File Sharing: بکاپ‌های داخل Documents در برنامه‌ی Files دیده شوند
    d['UIFileSharingEnabled'] = True
    d['LSSupportsOpeningDocumentsInPlace'] = True
    # فقط حالت عمودی (iPhone)
    d['UISupportedInterfaceOrientations'] = ['UIInterfaceOrientationPortrait']
    d.pop('UISupportedInterfaceOrientations~ipad', None)
    # برنامه رمزنگاری غیرمعاف استفاده نمی‌کند
    d['ITSAppUsesNonExemptEncryption'] = False

    with open(p, 'wb') as f:
        plistlib.dump(d, f, fmt=plistlib.FMT_XML, sort_keys=False)
    print('[Info.plist] DisplayName, FileSharing, Portrait-only OK')


def patch_framework_plist(target):
    p = IOS / 'Flutter' / 'AppFrameworkInfo.plist'
    if not p.exists():
        return  # در Flutterهای جدید ممکن است وجود نداشته باشد
    with open(p, 'rb') as f:
        d = plistlib.load(f)
    if 'MinimumOSVersion' in d:
        d['MinimumOSVersion'] = ver_str(target)
        with open(p, 'wb') as f:
            plistlib.dump(d, f, fmt=plistlib.FMT_XML, sort_keys=False)
        print(f'[AppFrameworkInfo.plist] MinimumOSVersion = {ver_str(target)}')


# ---------------------------------------------------------------- AppDelegate
def patch_appdelegate():
    p = IOS / 'Runner' / 'AppDelegate.swift'
    if not p.exists():
        warnings.append('AppDelegate.swift پیدا نشد؛ delegate اعلان‌ها اضافه نشد.')
        return
    s = read(p)
    if 'UNUserNotificationCenter' in s:
        print('[AppDelegate] قبلاً patch شده است.')
        return

    m = re.search(r'^(?P<indent>[ \t]*)return super\.application\(application, didFinishLaunchingWithOptions: launchOptions\)',
                  s, flags=re.M)
    if not m:
        warnings.append('در AppDelegate.swift الگوی didFinishLaunchingWithOptions پیدا نشد؛ '
                        'اعلان وقتی برنامه باز است ممکن است نمایش داده نشود.')
        return
    ind = m.group('indent')
    snippet = (f'{ind}// نمایش اعلان‌ها هنگامی که برنامه باز است (flutter_local_notifications)\n'
               f'{ind}if #available(iOS 10.0, *) {{\n'
               f'{ind}  UNUserNotificationCenter.current().delegate = self as UNUserNotificationCenterDelegate\n'
               f'{ind}}}\n')
    s = s[:m.start()] + snippet + s[m.start():]

    if 'import UserNotifications' not in s:
        if 'import UIKit' in s:
            s = s.replace('import UIKit', 'import UIKit\nimport UserNotifications', 1)
        else:
            s = s.replace('import Flutter', 'import Flutter\nimport UserNotifications', 1)
    write(p, s)
    print('[AppDelegate] UNUserNotificationCenter delegate اضافه شد.')


def main():
    if not IOS.exists():
        print(f'::error::پوشه‌ی ios پیدا نشد: {IOS}')
        sys.exit(1)
    target = patch_pbxproj()
    patch_podfile(target)
    patch_info_plist()
    patch_framework_plist(target)
    patch_appdelegate()

    for w in warnings:
        print(f'::warning::{w}')
    if errors:
        for e in errors:
            print(f'::error::{e}')
        sys.exit(1)
    print('iOS project prepared successfully.')


if __name__ == '__main__':
    main()
