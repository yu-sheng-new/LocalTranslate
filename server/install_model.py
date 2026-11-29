# -*- coding: utf-8 -*-
"""安装中英翻译模型（Argos / Opus-MT）"""
import sys
import argostranslate.package as P

def ensure(fc="en", tc="zh"):
    print(f"[args] 更新包索引 ...", flush=True)
    P.update_package_index()
    avail = P.get_available_packages()
    installed = {(p.from_code, p.to_code) for p in P.get_installed_packages()}
    if (fc, tc) in installed:
        print(f"[args] {fc}->{tc} 已安装，跳过")
        return True
    pkg = next((p for p in avail if p.from_code == fc and p.to_code == tc), None)
    if not pkg:
        print(f"[args] 找不到 {fc}->{tc} 包")
        return False
    print(f"[args] 下载安装 {fc}->{tc} ...", flush=True)
    P.install_from_path(pkg.download())
    print("[args] 完成")
    return True

if __name__ == "__main__":
    ok = ensure("en", "zh")
    # 反向也装上，方便以后扩展
    try:
        ensure("zh", "en")
    except Exception as e:
        print("[args] zh->en 跳过:", e)
    sys.exit(0 if ok else 1)