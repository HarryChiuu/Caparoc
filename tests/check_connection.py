#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CAPAROC 連接診斷工具
快速檢查與設備的網路連接狀態
"""

import sys
import socket
import time
from pathlib import Path

# 添加 src 目錄到路徑（本檔在 tests/ 底下，須往上一層才是專案根）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

# 必須早於任何 print：本檔滿是 emoji，cp950 主控台會炸 UnicodeEncodeError
from console_io import force_safe_stdio  # noqa: E402

force_safe_stdio()


def _default_ip():
    """預設目標 IP：優先讀 config.json，讀不到才用硬編後援。"""
    try:
        import app_config
        return app_config.get('device', 'default_ip')
    except Exception:
        return "192.168.50.111"


def check_ping(host):
    """檢查網路連通性 (ping)"""
    import subprocess
    import platform
    
    print(f"\n[1/4] 檢查網路連通性...")
    print(f"      執行: ping {host}")
    
    try:
        # Windows 使用 -n, Linux/Mac 使用 -c
        param = '-n' if platform.system().lower() == 'windows' else '-c'
        command = ['ping', param, '3', host]
        
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10
        )
        
        if result.returncode == 0:
            print(f"      ✅ 網路連通 (ping 成功)")
            return True
        else:
            print(f"      ❌ 網路不通 (ping 失敗)")
            return False
    except Exception as e:
        print(f"      ⚠️  無法執行 ping: {e}")
        return False

def check_port(host, port=44818):
    """檢查 EtherNet/IP 埠號是否開放"""
    print(f"\n[2/4] 檢查 EtherNet/IP 埠號...")
    print(f"      測試: {host}:{port}")
    
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(3)
        result = sock.connect_ex((host, port))
        sock.close()
        
        if result == 0:
            print(f"      ✅ 埠號開放 (Port {port})")
            return True
        else:
            print(f"      ❌ 埠號未開放 (Port {port})")
            print(f"         可能原因: 設備未啟動 EtherNet/IP 服務")
            return False
    except socket.timeout:
        print(f"      ❌ 連接超時")
        return False
    except Exception as e:
        print(f"      ⚠️  檢查失敗: {e}")
        return False

def check_cip_driver():
    """檢查 pycomm3 安裝"""
    print(f"\n[3/4] 檢查 pycomm3 安裝...")
    
    try:
        from pycomm3 import CIPDriver
        print(f"      ✅ pycomm3 已安裝")
        
        # 顯示版本
        try:
            import pycomm3
            version = pycomm3.__version__
            print(f"      版本: {version}")
        except Exception:
            pass
        
        return True
    except ImportError:
        print(f"      ❌ pycomm3 未安裝")
        print(f"         請在專案目錄執行: uv sync")
        return False

def check_device_connection(host):
    """嘗試建立 CIP 連接"""
    print(f"\n[4/4] 測試 CIP 連接...")
    
    try:
        from pycomm3 import CIPDriver
        
        print(f"      建立連接...")
        # 必須進入 context manager 才會真正開啟 CIP session，
        # 否則 generic_message() 會以「failed to send message」失敗（backend 走的也是這條）
        with CIPDriver(host) as driver:
            # CAPAROC **不支援**標準 Identity Object (Class 0x01)——讀它會回
            # 「Too much data」。與 backend.check_device_connection() 一致，
            # 改讀 Input Assembly (Class 0x04 / instance 0x65) 驗證連線。
            print(f"      讀取 Input Assembly...")
            response = driver.generic_message(
                service=0x0E,
                class_code=0x04,
                instance=0x65,
                attribute=3,
                connected=False
            )

            if response and hasattr(response, 'value') and len(response.value) >= 6:
                data = response.value
                print(f"      ✅ CIP 連接成功!")
                module_count = data[1]
                voltage = int.from_bytes(data[4:6], 'little') / 100.0
                print(f"      模組數量: {module_count}（共 {module_count * 4} 通道）")
                print(f"      系統電壓: {voltage:.1f}V")
                return True

            error = getattr(response, 'error', None) or '設備無回應或 Input Assembly 讀取失敗'
            print(f"      ❌ CIP 連接失敗: {error}")
            return False
            
    except Exception as e:
        print(f"      ❌ 連接異常: {e}")
        return False

def main():
    """主函數"""
    print("="*60)
    print("🔍 CAPAROC 連接診斷工具")
    print("="*60)
    
    # 設備 IP：命令列優先，其次 config.json 的 device.default_ip
    device_ip = sys.argv[1] if len(sys.argv) > 1 else _default_ip()
    print(f"\n目標設備: {device_ip}")
    
    # 執行檢查
    results = {
        'ping': check_ping(device_ip),
        'port': check_port(device_ip),
        'driver': check_cip_driver(),
        'connection': False
    }
    
    # 只有前面都成功才測試 CIP 連接
    if results['ping'] and results['port'] and results['driver']:
        results['connection'] = check_device_connection(device_ip)
    else:
        print(f"\n[4/4] 測試 CIP 連接...")
        print(f"      ⏭️  跳過 (前置檢查未通過)")
    
    # 總結
    print("\n" + "="*60)
    print("📊 診斷結果")
    print("="*60)
    
    total = len(results)
    passed = sum(results.values())
    
    print(f"\n通過: {passed}/{total}")
    print(f"  網路連通性: {'✅' if results['ping'] else '❌'}")
    print(f"  埠號開放:   {'✅' if results['port'] else '❌'}")
    print(f"  驅動安裝:   {'✅' if results['driver'] else '❌'}")
    print(f"  CIP 連接:   {'✅' if results['connection'] else '❌'}")
    
    # 建議
    print("\n" + "="*60)
    if passed == total:
        print("✅ 所有檢查通過! 設備連接正常")
        print("\n你可以運行:")
        print("  uv run python web/app.py              # Web UI（瀏覽器操作）")
        print("  uv run python src/caparoc_controller.py   # CLI")
    else:
        print("❌ 部分檢查失敗")
        print("\n💡 建議:")
        
        if not results['ping']:
            print("\n1. 網路連通性問題:")
            print("   - 檢查網路線是否插好")
            print("   - 檢查設備電源是否開啟")
            print(f"   - 確認 IP 位址正確: {device_ip}")
            print("   - 檢查電腦與設備是否在同一網段")
        
        if not results['port']:
            print("\n2. EtherNet/IP 埠號未開放:")
            print("   - 設備可能未啟動 EtherNet/IP 服務")
            print("   - 防火牆可能阻擋 Port 44818")
            print("   - 嘗試重啟設備")
        
        if not results['driver']:
            print("\n3. pycomm3 未安裝:")
            print("   在專案目錄執行: uv sync")
        
        if not results['connection'] and results['driver']:
            print("\n4. CIP 連接失敗:")
            print("   - 設備可能不支援 EtherNet/IP")
            print("   - EDS 檔案可能不匹配")
            print("   - 嘗試使用官方工具測試")
    
    print("="*60)

if __name__ == "__main__":
    main()
