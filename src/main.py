import sys
import os
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon

# 添加项目根目录到Python路径
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from src.core.hotspot_auto_recognition import HotspotAutoRecognitionWidget

# 添加src目录到Python路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 设置环境变量以支持高DPI显示
os.environ['QT_AUTO_SCREEN_SCALE_FACTOR'] = '1'
os.environ['QT_ENABLE_HIGHDPI_SCALING'] = '1'

from src.ui.main_window import MainWindow

def get_resource_path(relative_path):
    """获取资源文件的绝对路径，兼容开发环境和打包后环境"""
    try:
        # PyInstaller 创建临时文件夹并将路径存储在 _MEIPASS 中
        base_path = sys._MEIPASS
    except AttributeError:
        # 开发环境中使用当前文件的目录
        base_path = os.path.dirname(__file__)
    
    return os.path.join(base_path, relative_path)

def load_stylesheet(app):
    """加载样式表"""
    try:
        qss_file = Path(get_resource_path("resources/style1.qss"))
        if qss_file.exists():
            with open(qss_file, 'r', encoding='utf-8') as f:
                app.setStyleSheet(f.read())
    except Exception as e:
        print(f"加载样式失败: {e}")

def main():
    """主函数"""
    
    # 创建应用程序实例
    app = QApplication(sys.argv)
    
    # 设置应用程序属性
    app.setApplicationName("桁架疲劳自动筛选热点并截图工具")
    app.setApplicationVersion("1.0")
    app.setOrganizationName("XMH")
    # 应用全局样式
    load_stylesheet(app)
    
    # 设置应用程序图标
    icon_path = get_resource_path(os.path.join('resources', 'icons', 'app_icon.ico'))
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
        print(f"成功加载应用程序图标: {icon_path}")
    else:
        print(f"未找到应用程序图标: {icon_path}")
    
    # 创建主窗口
    main_window = MainWindow()
    main_window.show()
    
    # 运行应用程序
    sys.exit(app.exec())

if __name__ == "__main__":
    main()



# 上面是原版，正式交付时用，下边是带时间限制的试用版
# import sys
# import os
# from pathlib import Path
# from datetime import datetime, timedelta
# from PySide6.QtWidgets import QApplication, QMessageBox
# from PySide6.QtCore import Qt
# from PySide6.QtGui import QIcon

# # 添加项目根目录到Python路径
# project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# if project_root not in sys.path:
#     sys.path.insert(0, project_root)

# from src.core.hotspot_auto_recognition import HotspotAutoRecognitionWidget

# # 添加src目录到Python路径
# sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# # 设置环境变量以支持高DPI显示
# os.environ['QT_AUTO_SCREEN_SCALE_FACTOR'] = '1'
# os.environ['QT_ENABLE_HIGHDPI_SCALING'] = '1'

# from src.ui.main_window import MainWindow

# # 设置过期时间 - 在这里修改你想要的过期日期
# EXPIRE_DATE = datetime(2025, 10, 15, 23, 59, 59)  # 2025年10月15日过期

# def check_expiration():
#     """检查软件是否过期"""
#     current_time = datetime.now()
    
#     if current_time > EXPIRE_DATE:
#         return False, f"软件已于 {EXPIRE_DATE.strftime('%Y年%m月%d日')} 过期，请联系开发者获取新版本。"
    
#     # 计算剩余天数
#     days_left = (EXPIRE_DATE - current_time).days
#     if days_left <= 7:  # 剩余7天时开始提醒
#         return True, f"软件将在 {days_left} 天后过期（{EXPIRE_DATE.strftime('%Y年%m月%d日')}），请及时联系开发者。"
    
#     return True, None

# def get_resource_path(relative_path):
#     """获取资源文件的绝对路径，兼容开发环境和打包后环境"""
#     try:
#         # PyInstaller 创建临时文件夹并将路径存储在 _MEIPASS 中
#         base_path = sys._MEIPASS
#     except AttributeError:
#         # 开发环境中使用当前文件的目录
#         base_path = os.path.dirname(__file__)
    
#     return os.path.join(base_path, relative_path)

# def load_stylesheet(app):
#     """加载样式表"""
#     try:
#         qss_file = Path(get_resource_path("resources/style1.qss"))
#         if qss_file.exists():
#             with open(qss_file, 'r', encoding='utf-8') as f:
#                 app.setStyleSheet(f.read())
#     except Exception as e:
#         print(f"加载样式失败: {e}")

# def show_expiration_message(message, is_expired=False):
#     """显示过期信息对话框"""
#     app = QApplication.instance()
#     if app is None:
#         app = QApplication(sys.argv)
    
#     msg_box = QMessageBox()
#     msg_box.setWindowTitle("软件过期提醒" if not is_expired else "软件已过期")
#     msg_box.setText(message)
    
#     if is_expired:
#         msg_box.setIcon(QMessageBox.Critical)
#         msg_box.setStandardButtons(QMessageBox.Ok)
#     else:
#         msg_box.setIcon(QMessageBox.Warning)
#         msg_box.setStandardButtons(QMessageBox.Ok)
    
#     msg_box.exec()

# def main():
#     """主函数"""
    
#     # 检查软件是否过期
#     is_valid, message = check_expiration()
    
#     if not is_valid:
#         # 软件已过期，显示消息后退出
#         show_expiration_message(message, is_expired=True)
#         sys.exit(1)
    
#     # 创建应用程序实例
#     app = QApplication(sys.argv)
    
#     # 如果有过期提醒消息，显示它
#     if message:
#         show_expiration_message(message, is_expired=False)
    
#     # 设置应用程序属性
#     app.setApplicationName("桁架疲劳自动筛选热点并截图工具")
#     app.setApplicationVersion("1.0")
#     app.setOrganizationName("XMH")
#     # 应用全局样式
#     load_stylesheet(app)
    
#     # 设置应用程序图标
#     icon_path = get_resource_path(os.path.join('resources', 'icons', 'app_icon.ico'))
#     if os.path.exists(icon_path):
#         app.setWindowIcon(QIcon(icon_path))
#         print(f"成功加载应用程序图标: {icon_path}")
#     else:
#         print(f"未找到应用程序图标: {icon_path}")
    
#     # 创建主窗口
#     main_window = MainWindow()
#     main_window.show()
    
#     # 运行应用程序
#     sys.exit(app.exec())

# if __name__ == "__main__":
#     main()

#下边是按天数，防止修改系统时间的版本
# import sys
# import os
# from pathlib import Path
# from datetime import datetime, timedelta
# import hashlib
# import base64
# from PySide6.QtWidgets import QApplication, QMessageBox
# from PySide6.QtCore import Qt, QStandardPaths
# from PySide6.QtGui import QIcon

# # 添加项目根目录到Python路径
# project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# if project_root not in sys.path:
#     sys.path.insert(0, project_root)

# from src.core.hotspot_auto_recognition import HotspotAutoRecognitionWidget

# # 添加src目录到Python路径
# sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# # 设置环境变量以支持高DPI显示
# os.environ['QT_AUTO_SCREEN_SCALE_FACTOR'] = '1'
# os.environ['QT_ENABLE_HIGHDPI_SCALING'] = '1'

# from src.ui.main_window import MainWindow

# # 试用期天数
# TRIAL_DAYS = 22  # 30天试用期

# def get_app_data_path():
#     """获取应用数据存储路径"""
#     app_data_dir = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
#     if not app_data_dir:
#         app_data_dir = os.path.expanduser("~/.hotspot_truss")
    
#     os.makedirs(app_data_dir, exist_ok=True)
#     return app_data_dir

# def get_machine_fingerprint():
#     """获取机器指纹（简单版本）"""
#     import platform
#     import uuid
    
#     # 获取机器的一些唯一信息
#     machine_info = f"{platform.machine()}{platform.processor()}{uuid.getnode()}"
#     return hashlib.md5(machine_info.encode()).hexdigest()

# def encode_data(data):
#     """简单的数据编码"""
#     return base64.b64encode(str(data).encode()).decode()

# def decode_data(encoded_data):
#     """简单的数据解码"""
#     try:
#         return base64.b64decode(encoded_data.encode()).decode()
#     except:
#         return None

# def get_trial_info_file():
#     """获取试用信息文件路径"""
#     app_data_dir = get_app_data_path()
#     return os.path.join(app_data_dir, ".trial_info")

# def create_trial_record():
#     """创建试用记录"""
#     current_time = datetime.now()
#     machine_fp = get_machine_fingerprint()
    
#     # 创建试用信息
#     trial_info = {
#         'start_time': current_time.isoformat(),
#         'machine_fp': machine_fp,
#         'checksum': hashlib.md5(f"{current_time.isoformat()}{machine_fp}".encode()).hexdigest()
#     }
    
#     # 保存到文件
#     trial_file = get_trial_info_file()
#     try:
#         with open(trial_file, 'w') as f:
#             f.write(encode_data(f"{trial_info['start_time']}|{trial_info['machine_fp']}|{trial_info['checksum']}"))
        
#         # 设置文件为隐藏（Windows）
#         if os.name == 'nt':
#             os.system(f'attrib +h "{trial_file}"')
            
#         return True
#     except Exception as e:
#         print(f"创建试用记录失败: {e}")
#         return False

# def verify_trial_record():
#     """验证试用记录"""
#     trial_file = get_trial_info_file()
    
#     if not os.path.exists(trial_file):
#         return None
    
#     try:
#         with open(trial_file, 'r') as f:
#             encoded_data = f.read().strip()
        
#         decoded_data = decode_data(encoded_data)
#         if not decoded_data:
#             return None
        
#         parts = decoded_data.split('|')
#         if len(parts) != 3:
#             return None
        
#         start_time_str, machine_fp, checksum = parts
        
#         # 验证校验和
#         expected_checksum = hashlib.md5(f"{start_time_str}{machine_fp}".encode()).hexdigest()
#         if checksum != expected_checksum:
#             return None
        
#         # 验证机器指纹
#         current_machine_fp = get_machine_fingerprint()
#         if machine_fp != current_machine_fp:
#             return None
        
#         # 解析开始时间
#         start_time = datetime.fromisoformat(start_time_str)
#         return start_time
        
#     except Exception as e:
#         print(f"验证试用记录失败: {e}")
#         return None

# def check_trial_expiration():
#     """检查试用是否过期（防止时间回调）"""
#     trial_start = verify_trial_record()
#     current_time = datetime.now()
    
#     if trial_start is None:
#         # 首次运行，创建试用记录
#         if create_trial_record():
#             return True, f"欢迎使用！您有 {TRIAL_DAYS} 天的试用期。"
#         else:
#             return False, "无法创建试用记录，请联系开发者。"
    
#     # 检查是否有时间回调（系统时间小于记录的开始时间）
#     if current_time < trial_start:
#         return False, "检测到系统时间异常，请调整系统时间后重试。如需继续使用，请联系开发者。"
    
#     # 计算已使用天数
#     days_used = (current_time - trial_start).days
#     days_left = TRIAL_DAYS - days_used
    
#     if days_left <= 0:
#         return False, f"试用期已结束（{TRIAL_DAYS}天），请联系开发者获取正式版本。"
    
#     if days_left <= 3:  # 剩余3天时开始提醒
#         return True, f"试用期剩余 {days_left} 天，请及时联系开发者获取正式版本。"
    
#     return True, None

# def get_resource_path(relative_path):
#     """获取资源文件的绝对路径，兼容开发环境和打包后环境"""
#     try:
#         # PyInstaller 创建临时文件夹并将路径存储在 _MEIPASS 中
#         base_path = sys._MEIPASS
#     except AttributeError:
#         # 开发环境中使用当前文件的目录
#         base_path = os.path.dirname(__file__)
    
#     return os.path.join(base_path, relative_path)

# def load_stylesheet(app):
#     """加载样式表"""
#     try:
#         qss_file = Path(get_resource_path("resources/style1.qss"))
#         if qss_file.exists():
#             with open(qss_file, 'r', encoding='utf-8') as f:
#                 app.setStyleSheet(f.read())
#     except Exception as e:
#         print(f"加载样式失败: {e}")

# def show_trial_message(message, is_expired=False):
#     """显示试用信息对话框"""
#     app = QApplication.instance()
#     if app is None:
#         app = QApplication(sys.argv)
    
#     msg_box = QMessageBox()
#     msg_box.setWindowTitle("试用版提醒" if not is_expired else "试用期已结束")
#     msg_box.setText(message)
    
#     if is_expired:
#         msg_box.setIcon(QMessageBox.Critical)
#         msg_box.setStandardButtons(QMessageBox.Ok)
#     else:
#         msg_box.setIcon(QMessageBox.Information if "欢迎" in message else QMessageBox.Warning)
#         msg_box.setStandardButtons(QMessageBox.Ok)
    
#     msg_box.exec()

# def main():
#     """主函数"""
    
#     # 检查试用是否过期
#     is_valid, message = check_trial_expiration()
    
#     if not is_valid:
#         # 试用已过期或检测到异常，显示消息后退出
#         show_trial_message(message, is_expired=True)
#         sys.exit(1)
    
#     # 创建应用程序实例
#     app = QApplication(sys.argv)
    
#     # 如果有试用提醒消息，显示它
#     if message:
#         show_trial_message(message, is_expired=False)
    
#     # 设置应用程序属性
#     app.setApplicationName("桁架疲劳自动筛选热点并截图工具")
#     app.setApplicationVersion("1.0")
#     app.setOrganizationName("XMH")
#     # 应用全局样式
#     load_stylesheet(app)
    
#     # 设置应用程序图标
#     icon_path = get_resource_path(os.path.join('resources', 'icons', 'app_icon.ico'))
#     if os.path.exists(icon_path):
#         app.setWindowIcon(QIcon(icon_path))
#         print(f"成功加载应用程序图标: {icon_path}")
#     else:
#         print(f"未找到应用程序图标: {icon_path}")
    
#     # 创建主窗口
#     main_window = MainWindow()
#     main_window.show()
    
#     # 运行应用程序
#     sys.exit(app.exec())

# if __name__ == "__main__":
#     main()