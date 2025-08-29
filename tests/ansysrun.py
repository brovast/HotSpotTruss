# from ansys.mapdl.core import launch_mapdl

# # 启动MAPDL
# # mapdl = launch_mapdl()
# # mapdl = launch_mapdl(ansys_path=r"D:\software\ANSYS Inc\v221\ansys\bin\winx64\ANSYS221.exe")
# mapdl = launch_mapdl(additional_switches="-np 1")

# # 进入后处理器
# mapdl.post1()

# # 读取第一个结果文件
# mapdl.file(r"D:\XMH_PROJECT\PythonProject\YJNY\HotSpotTruss\testdata\Wymin", "rst")

# # 设置到最后一步
# mapdl.set("LAST")

# # 获取当前载荷步号
# lsnum = mapdl.get("LSNUM", "active", "0", "set", "lstp")

# # 定义载荷工况1
# mapdl.lcdef(1, lsnum)

# # 读取第二个结果文件
# mapdl.file(r"D:\XMH_PROJECT\PythonProject\YJNY\HotSpotTruss\testdata\Wymax", "rst")

# # 设置到最后一步
# mapdl.set("LAST")

# # 执行载荷工况减法操作
# mapdl.lcoper("SUB", 1)

from ansys.mapdl.core import launch_mapdl
import os

# 强制清理临时目录
os.system('del /q C:\\Users\\xmh\\AppData\\Local\\Temp\\ansys_*')

try:
    mapdl = launch_mapdl(
        ansys_path="D:/software/ANSYS Inc/v221/ansys/bin/winx64/ANSYS221.exe",
        license_type="ANSYS",
        license_server_path="1055@localhost",
        additional_switches="-np 1",
        override=True  # 强制重新启动
    )
    print("MAPDL启动成功！")
except Exception as e:
    print(f"启动失败: {e}")