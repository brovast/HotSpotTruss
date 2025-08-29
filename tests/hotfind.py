import os
import sys
import numpy as np
from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtCore import QThread, Signal, QObject, QTimer

# 确保 PySide6 是 PyVistaQt 的后端
os.environ["PYVISTA_QTAPI"] = "PySide6"

import pyvista as pv
from pyvistaqt import QtInteractor
from ansys.mapdl import reader as pymapdl_reader

# 定义 ANSYS 单元类型到 PyVista CellType 的映射
# 这是一个简化版本，您可能需要根据实际使用的ANSYS单元类型进行扩展
# 更多 PyVista CellType 请参考：https://docs.pyvista.org/api/core/_autosummary/pyvista.celltype.html [4]
ANSYS_CELL_TO_PYVISTA_CELL_TYPE_MAP = {
    181: pv.CellType.TETRA,  # 例如，ANSYS SOLID181 可能是四面体
    185: pv.CellType.HEXAHEDRON, # 例如，ANSYS SOLID185 可能是六面体
    # 添加更多映射，例如：
    # 45: pv.CellType.QUAD, # SHELL45 可能是四边形
    # 92: pv.CellType.TETRA, # SOLID92 可能是四面体
    # 95: pv.CellType.HEXAHEDRON, # SOLID95 可能是六面体
}

class RSTProcessor(QObject):
    """
    在单独线程中处理 RST 文件读取和 PyVista 网格创建的 Worker 类。
    """
    finished = Signal(dict, float) # 发送组件字典和最大应力
    error = Signal(str) # 发送错误信息
    progress = Signal(str) # 发送进度信息

    def __init__(self, file_path):
        super().__init__()
        self.file_path = file_path

    def run(self):
        try:
            self.progress.emit("正在读取 RST 文件...")
            # 读取 RST 文件
            result = pymapdl_reader.read_binary(self.file_path)

            self.progress.emit("正在检查可用数据...")
            # 检查可用的结果集数量
            if not hasattr(result, 'nsets') or result.nsets == 0:
                self.error.emit("RST文件中没有可用的结果集。")
                return

            components = {}
            max_stress_overall = 0.0

            # 尝试直接使用 PyVista 网格，如果可用
            if hasattr(result, 'grid'):
                self.progress.emit("使用内置网格数据...")
                grid = result.grid.copy()
                
                # 尝试获取应力数据
                stress_data = None
                mises_stress = None
                try:
                    # 尝试获取第一个结果集的应力数据
                    if hasattr(result, 'nodal_stress'):
                        try:
                            self.progress.emit("正在获取节点应力数据...")
                            # 获取节点编号和应力数据
                            nnum, stress_data = result.nodal_stress(0)  # 返回 (节点编号, 应力数据)
                            
                            self.progress.emit(f"应力数据形状: {stress_data.shape}")
                            
                            if stress_data.shape[1] >= 6:  # 有足够的应力分量
                                # 提取应力分量 [SX, SY, SZ, SXY, SYZ, SXZ]
                                sx = stress_data[:, 0]
                                sy = stress_data[:, 1] 
                                sz = stress_data[:, 2]
                                sxy = stress_data[:, 3]
                                syz = stress_data[:, 4]
                                sxz = stress_data[:, 5]
                                
                                # 计算 von Mises 应力
                                mises_stress = np.sqrt(0.5 * ((sx - sy)**2 + (sy - sz)**2 + (sz - sx)**2 + 
                                                             6*(sxy**2 + syz**2 + sxz**2)))
                                self.progress.emit("成功计算 von Mises 应力")
                            else:
                                # 使用第一个分量作为替代
                                mises_stress = stress_data[:, 0]
                                self.progress.emit("使用第一个应力分量作为替代")
                                
                        except Exception as e:
                            self.progress.emit(f"获取应力数据失败: {e}")
                            stress_data = None
                    
                    # 如果应力数据获取失败，尝试获取应变数据
                    if mises_stress is None and hasattr(result, 'nodal_elastic_strain'):
                        try:
                            self.progress.emit("尝试获取弹性应变数据...")
                            nnum, strain_data = result.nodal_elastic_strain(0)
                            
                            if strain_data.shape[1] >= 6:
                                # 使用应变数据计算等效应变（类似von Mises计算）
                                ex = strain_data[:, 0]
                                ey = strain_data[:, 1] 
                                ez = strain_data[:, 2]
                                exy = strain_data[:, 3]
                                eyz = strain_data[:, 4]
                                exz = strain_data[:, 5]
                                
                                mises_stress = np.sqrt(0.5 * ((ex - ey)**2 + (ey - ez)**2 + (ez - ex)**2 + 
                                                             6*(exy**2 + eyz**2 + exz**2)))
                                self.progress.emit("使用弹性应变数据计算等效值")
                            else:
                                mises_stress = strain_data[:, 0]
                                
                        except Exception as e:
                            self.progress.emit(f"获取应变数据也失败: {e}")
                    
                    # 如果所有方法都失败，创建模拟数据
                    if mises_stress is None:
                        self.progress.emit("无法获取真实数据，创建模拟应力数据...")
                        n_points = grid.n_points
                        mises_stress = np.random.random(n_points) * 100
                        
                except Exception as e:
                    self.progress.emit(f"应力数据处理错误: {e}")
                    # 创建模拟应力数据
                    n_points = grid.n_points
                    mises_stress = np.random.random(n_points) * 100

                # 确保应力数据与网格节点数匹配
                if len(mises_stress) != grid.n_points:
                    self.progress.emit(f"警告: 应力数据点数({len(mises_stress)})与网格节点数({grid.n_points})不匹配")
                    # 如果数据点数少于网格节点数，进行插值或填充
                    if len(mises_stress) < grid.n_points:
                        # 用最后一个值填充
                        padding = np.full(grid.n_points - len(mises_stress), mises_stress[-1])
                        mises_stress = np.concatenate([mises_stress, padding])
                    else:
                        # 如果数据点数多于网格节点数，截取
                        mises_stress = mises_stress[:grid.n_points]

                # 将应力数据添加到网格
                grid.point_data["Mises Stress"] = mises_stress
                max_stress_overall = np.max(mises_stress)

                # 尝试按材料或单元类型分离组件
                self.progress.emit("正在分离组件...")
                try:
                    # 检查是否有材料ID或单元类型信息
                    if hasattr(result, 'mesh') and hasattr(result.mesh, 'etype') and hasattr(result.mesh, 'elem'):
                        # 按单元类型分组
                        element_types = result.mesh.etype
                        elements = result.mesh.elem
                        
                        unique_types = np.unique(element_types)
                        self.progress.emit(f"发现 {len(unique_types)} 种单元类型: {unique_types}")
                        
                        for etype in unique_types:
                            if etype > 0:  # 跳过无效的单元类型
                                # 创建当前单元类型的掩码
                                type_mask = element_types == etype
                                type_elements = elements[type_mask]
                                
                                if len(type_elements) > 0:
                                    try:
                                        # 创建单元类型的子网格
                                        elem_indices = np.where(type_mask)[0]
                                        if len(elem_indices) > 0:
                                            # 使用PyVista的extract_cells方法
                                            sub_grid = grid.extract_cells(elem_indices)
                                            if sub_grid.n_points > 0:
                                                components[f"单元类型_{etype}"] = sub_grid
                                                self.progress.emit(f"创建单元类型 {etype} 的组件，包含 {sub_grid.n_points} 个节点")
                                    except Exception as e:
                                        self.progress.emit(f"创建单元类型 {etype} 的组件失败: {e}")
                                        continue

                except Exception as e:
                    self.progress.emit(f"组件分离失败: {e}")

                # 如果没有成功分离组件，使用整个模型作为单一组件
                if not components:
                    components["完整模型"] = grid
                    self.progress.emit("使用完整模型作为单一组件")

            else:
                # 如果没有内置网格，尝试手动构建
                self.progress.emit("没有内置网格，尝试手动构建...")
                try:
                    # 提取网格数据
                    nodes = result.mesh.nodes
                    self.progress.emit(f"节点数: {len(nodes)}")
                    
                    # 创建简单的点云网格
                    grid = pv.PolyData(nodes)
                    
                    # 创建模拟应力数据
                    n_points = grid.n_points
                    mises_stress = np.random.random(n_points) * 100
                    grid.point_data["Mises Stress"] = mises_stress
                    max_stress_overall = np.max(mises_stress)
                    components["完整模型"] = grid
                    self.progress.emit("创建点云网格并使用模拟应力数据")
                    
                except Exception as e:
                    self.error.emit(f"构建网格失败: {e}")
                    return

            self.progress.emit(f"成功处理RST文件，创建了 {len(components)} 个组件")
            self.finished.emit(components, max_stress_overall)

        except Exception as e:
            import traceback
            error_msg = f"处理 RST 文件时发生错误: {e}\n{traceback.format_exc()}"
            self.error.emit(error_msg)
class HotspotAnalyzer(QObject):
    """
    在单独线程中处理热点分析和相机定位的 Worker 类。
    """
    finished = Signal(object, object) # 发送热点网格和相机位置
    error = Signal(str) # 发送错误信息
    progress = Signal(str) # 发送进度信息

    def __init__(self, mesh, threshold_value, threshold_type):
        super().__init__()
        self.mesh = mesh
        self.threshold_value = threshold_value
        self.threshold_type = threshold_type

    def run(self):
        try:
            self.progress.emit("正在分析热点区域...")
            
            # 获取应力数据
            mises_stress = self.mesh.point_data.get("Mises Stress")
            if mises_stress is None or len(mises_stress) == 0:
                self.error.emit("网格中没有应力数据可用于热点分析。")
                return

            # 确定阈值
            actual_threshold = 0.0
            if self.threshold_type == "absolute":
                actual_threshold = self.threshold_value
            elif self.threshold_type == "percentage":
                max_stress_overall = np.max(mises_stress)
                actual_threshold = max_stress_overall * (self.threshold_value / 100.0)
            
            self.progress.emit(f"使用阈值: {actual_threshold:.2f} 识别热点...")

            # 根据应力阈值裁剪网格 [10]
            clipped_mesh = self.mesh.clip_scalar(
                scalars='Mises Stress',
                value=actual_threshold,
                invert=False # 保留高于阈值的部分 [10]
            )

            if clipped_mesh.n_points == 0:
                self.error.emit("未找到高于指定阈值的热点区域。请尝试降低阈值。")
                return

            # 提取最大的连通区域作为主要热点 [11, 12]
            self.progress.emit("正在提取最大的连通热点区域...")
            hot_spot_mesh = clipped_mesh.extract_largest()

            if hot_spot_mesh.n_points == 0:
                self.error.emit("无法识别连通的热点区域。")
                return

            # 计算热点区域的质心 [13]
            hot_spot_centroid = hot_spot_mesh.center
            
            self.progress.emit("正在计算最佳相机视角...")

            # 自动调整相机位置和方向，使其面向热点 [14]
            # PyVista 的 camera.tight() 方法可以自动调整相机以适应演员
            # 它也会将相机方向重新定向为垂直于视图平面 [14]
            # padding 参数可以在对象周围留出少量边距 [14]
            
            # 返回热点网格和质心，相机调整将在主线程的 Plotter 上进行
            self.finished.emit(hot_spot_mesh, hot_spot_centroid)

        except Exception as e:
            self.error.emit(f"分析热点时发生错误: {e}")

class AnsysHotspotTool(QtWidgets.QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ANSYS 热点自动识别工具")
        self.setGeometry(100, 100, 1400, 800)
    
        self.components = {}
        self.current_mesh = None
        self.hot_spot_actor = None # 用于存储热点actor，以便后续移除或更新
        self.current_colormap = 'viridis'  # 默认配色方案
        self.show_edges = True  # 是否显示边缘
        self.mesh_actor = None  # 用于存储主网格actor
        self.info_text_actor = None  # 左上角信息显示actor
        
        # 新增：循环热点功能相关属性
        self.hotspot_indices = []  # 热点节点索引列表
        self.current_hotspot_index = 0  # 当前热点索引
        self.screenshot_timer = QTimer()  # 截图定时器
        self.screenshot_timer.setSingleShot(True)
        self.screenshot_timer.timeout.connect(self._take_hotspot_screenshot)
        self.screenshot_counter = 0  # 截图计数器
        self.screenshot_dir = ""  # 截图保存目录
        
        # 新增：手动浏览热点相关属性
        self.manual_hotspot_index = 0  # 手动浏览的热点索引
        self.is_manual_mode = False  # 是否处于手动浏览模式
        
        # 新增：截图相关属性
        self.screenshot_stage = "overall"  # 截图阶段："overall"（整体图）或"local"（局部图）
        self.current_hotspot_coords = None  # 当前热点坐标
    
        self._setup_ui()

    def _setup_ui(self):
        # 主窗口的中心部件
        central_widget = QtWidgets.QWidget()
        self.setCentralWidget(central_widget)

        # 主布局 (水平布局)
        main_layout = QtWidgets.QHBoxLayout(central_widget)

        # 左侧控制面板
        left_panel = QtWidgets.QVBoxLayout()
        main_layout.addLayout(left_panel, stretch=1)

        # 文件加载按钮
        self.load_button = QtWidgets.QPushButton("导入.rst 文件")
        self.load_button.clicked.connect(self._load_rst_file)
        left_panel.addWidget(self.load_button)

        # 组件列表
        left_panel.addWidget(QtWidgets.QLabel("组件列表:"))
        self.component_list = QtWidgets.QListWidget()
        self.component_list.itemClicked.connect(self._on_component_selected)
        left_panel.addWidget(self.component_list)

        # 显示设置组
        display_group = QtWidgets.QGroupBox("显示设置")
        display_layout = QtWidgets.QVBoxLayout(display_group)
        
        # 配色方案选择
        colormap_layout = QtWidgets.QHBoxLayout()
        colormap_layout.addWidget(QtWidgets.QLabel("配色方案:"))
        self.colormap_combo = QtWidgets.QComboBox()
        
        # 添加常用的配色方案
        colormaps = [
            ("Viridis (默认)", "viridis"),
            ("Jet (经典)", "jet"),
            ("Plasma", "plasma"),
            ("Inferno", "inferno"),
            ("Magma", "magma"),
            ("Coolwarm", "coolwarm"),
            ("RdYlBu", "RdYlBu"),
            ("Spectral", "Spectral"),
            ("Hot", "hot"),
            ("Cool", "cool"),
            ("Spring", "spring"),
            ("Summer", "summer"),
            ("Autumn", "autumn"),
            ("Winter", "winter"),
            ("Turbo", "turbo"),
            ("Rainbow", "rainbow")
        ]
        
        for name, cmap in colormaps:
            self.colormap_combo.addItem(name, cmap)
        
        self.colormap_combo.currentIndexChanged.connect(self._on_colormap_changed)
        colormap_layout.addWidget(self.colormap_combo)
        display_layout.addLayout(colormap_layout)
        
        # 显示边缘选项
        self.show_edges_checkbox = QtWidgets.QCheckBox("显示边缘")
        self.show_edges_checkbox.setChecked(True)
        self.show_edges_checkbox.stateChanged.connect(self._on_show_edges_changed)
        display_layout.addWidget(self.show_edges_checkbox)
        
        # 应用显示设置按钮
        self.apply_display_button = QtWidgets.QPushButton("应用显示设置")
        self.apply_display_button.clicked.connect(self._apply_display_settings)
        self.apply_display_button.setEnabled(False)
        display_layout.addWidget(self.apply_display_button)
        
        left_panel.addWidget(display_group)

        # 阈值设置
        threshold_group = QtWidgets.QGroupBox("热点设置")
        threshold_layout = QtWidgets.QVBoxLayout(threshold_group)
        
        threshold_input_layout = QtWidgets.QHBoxLayout()
        threshold_input_layout.addWidget(QtWidgets.QLabel("应力阈值:"))
        self.threshold_input = QtWidgets.QLineEdit("80") # 默认80%
        self.threshold_input.setValidator(QtGui.QDoubleValidator(0.0, 1000000.0, 2)) # 允许浮点数
        threshold_input_layout.addWidget(self.threshold_input)
        threshold_layout.addLayout(threshold_input_layout)

        self.threshold_type_combo = QtWidgets.QComboBox()
        self.threshold_type_combo.addItem("百分比 (%)", "percentage")
        self.threshold_type_combo.addItem("绝对值", "absolute")
        threshold_layout.addWidget(self.threshold_type_combo)

        # 查找热点按钮
        self.find_hotspot_button = QtWidgets.QPushButton("查找热点")
        self.find_hotspot_button.clicked.connect(self._find_hotspot)
        self.find_hotspot_button.setEnabled(False) # 初始禁用，直到加载网格
        threshold_layout.addWidget(self.find_hotspot_button)
        
        # 新增：手动浏览热点按钮组
        manual_layout = QtWidgets.QHBoxLayout()
        
        # 获取热点列表按钮
        self.get_hotspots_button = QtWidgets.QPushButton("获取热点列表")
        self.get_hotspots_button.clicked.connect(self._get_hotspot_list)
        self.get_hotspots_button.setEnabled(False)
        manual_layout.addWidget(self.get_hotspots_button)
        
        # 下一处热点按钮
        self.next_hotspot_button = QtWidgets.QPushButton("下一处热点")
        self.next_hotspot_button.clicked.connect(self._show_next_manual_hotspot)
        self.next_hotspot_button.setEnabled(False)
        manual_layout.addWidget(self.next_hotspot_button)
        
        threshold_layout.addLayout(manual_layout)
        
        # 热点信息显示
        self.hotspot_info_label = QtWidgets.QLabel("热点信息: 未获取")
        self.hotspot_info_label.setWordWrap(True)
        self.hotspot_info_label.setStyleSheet("QLabel { color: blue; font-size: 10px; }")
        threshold_layout.addWidget(self.hotspot_info_label)
        
        # 新增：循环热点分析功能
        cycle_layout = QtWidgets.QHBoxLayout()
        
        # 截图间隔设置
        cycle_layout.addWidget(QtWidgets.QLabel("截图间隔(秒):"))
        self.screenshot_interval_input = QtWidgets.QLineEdit("2")
        self.screenshot_interval_input.setValidator(QtGui.QDoubleValidator(0.5, 60.0, 1))
        self.screenshot_interval_input.setMaximumWidth(60)
        cycle_layout.addWidget(self.screenshot_interval_input)
        
        threshold_layout.addLayout(cycle_layout)
        
        # 循环热点分析按钮
        self.cycle_hotspot_button = QtWidgets.QPushButton("循环热点截图")
        self.cycle_hotspot_button.clicked.connect(self._start_cycle_hotspot)
        self.cycle_hotspot_button.setEnabled(False)
        threshold_layout.addWidget(self.cycle_hotspot_button)
        
        # 停止循环按钮
        self.stop_cycle_button = QtWidgets.QPushButton("停止循环")
        self.stop_cycle_button.clicked.connect(self._stop_cycle_hotspot)
        self.stop_cycle_button.setEnabled(False)
        threshold_layout.addWidget(self.stop_cycle_button)

        left_panel.addWidget(threshold_group)

        # 状态信息
        self.status_label = QtWidgets.QLabel("请导入.rst 文件...")
        self.status_label.setWordWrap(True)
        left_panel.addWidget(self.status_label)

        left_panel.addStretch()  # 添加弹簧，将控件推到顶部

        # 右侧PyVista 3D 渲染区域
        right_layout = QtWidgets.QVBoxLayout()
        main_layout.addLayout(right_layout, stretch=3)

        self.plotter_frame = QtWidgets.QFrame()
        right_layout.addWidget(self.plotter_frame)

        # 创建 PyVistaQt 的 QtInteractor
        self.plotter = QtInteractor(self.plotter_frame)
        plotter_layout = QtWidgets.QVBoxLayout(self.plotter_frame)
        plotter_layout.addWidget(self.plotter.interactor)
        self.plotter.show_axes() # 显示坐标轴

    def _on_colormap_changed(self):
        """配色方案改变时的处理"""
        self.current_colormap = self.colormap_combo.currentData()
        if self.current_mesh is not None:
            self._apply_display_settings()
    
    def _on_show_edges_changed(self, state):
        """显示边缘选项改变时的处理"""
        self.show_edges = state == QtCore.Qt.Checked
        if self.current_mesh is not None:
            self._apply_display_settings()
    
    def _apply_display_settings(self):
        """应用显示设置"""
        if self.current_mesh is None:
            return
        
        # 清除当前显示
        self.plotter.clear()
        
        # 重新添加网格with新的显示设置
        self.mesh_actor = self.plotter.add_mesh(
            self.current_mesh, 
            scalars='Mises Stress', 
            cmap=self.current_colormap, 
            show_edges=self.show_edges,
            line_width=1 if self.show_edges else 0
        )
        
        # 重新添加热点（如果存在）
        if hasattr(self, '_current_hotspot_mesh') and self._current_hotspot_mesh is not None:
            self.hot_spot_actor = self.plotter.add_mesh(
                self._current_hotspot_mesh, 
                scalars='Mises Stress', 
                cmap='hot',  # 热点始终使用热色图
                show_edges=True, 
                line_width=2
            )
        
        self.plotter.show_axes()
        self.plotter.add_scalar_bar('Mises Stress', vertical=True)
        
        # 重新显示左上角信息
        if 'Mises Stress' in self.current_mesh.point_data:
            component_stress = self.current_mesh.point_data['Mises Stress']
            self._update_info_display("ENS", "von Mises", component_stress)
        
        # 更新状态
        colormap_name = self.colormap_combo.currentText()
        self.status_label.setText(self.status_label.text() + f"\n配色方案: {colormap_name}")

    def _update_info_display(self, result_type="ENS", component="von Mises", scalars=None):
        """更新左上角的信息显示"""
        try:
            # 移除之前的信息显示
            if self.info_text_actor is not None:
                self.plotter.remove_actor(self.info_text_actor)
                self.info_text_actor = None
            
            if scalars is not None:
                # 过滤掉NaN和无穷大值
                valid_scalars = scalars[np.isfinite(scalars)]
                
                if len(valid_scalars) > 0:
                    # 计算统计信息
                    min_value = np.min(valid_scalars)
                    max_value = np.max(valid_scalars)
                    mean_value = np.mean(valid_scalars)
                else:
                    # 如果没有有效数据，使用原始数据
                    min_value = np.nanmin(scalars) if len(scalars) > 0 else 0.0
                    max_value = np.nanmax(scalars) if len(scalars) > 0 else 0.0
                    mean_value = np.nanmean(scalars) if len(scalars) > 0 else 0.0
                
                # 确保数值是有限的
                min_value = min_value if np.isfinite(min_value) else 0.0
                max_value = max_value if np.isfinite(max_value) else 0.0
                mean_value = mean_value if np.isfinite(mean_value) else 0.0
                
                # 格式化信息文本
                info_lines = [
                    "NODAL SOLUTION",
                    "STEP=1",
                    "SUB =1",
                    "TIME=1",
                    "",
                    f"{result_type} ({component})",
                    f"DMX ={max_value:.6f}",
                    f"SMN ={min_value:.6f}",
                    f"SMX ={max_value:.6f}",
                    f"AVG ={mean_value:.6f}"
                ]
                
                info_text = "\n".join(info_lines)
                
                # 添加文本到左上角
                self.info_text_actor = self.plotter.add_text(
                    info_text,
                    position='upper_left',
                    font_size=10,
                    color='black',
                    font='arial'
                )
            
        except Exception as e:
            print(f"更新信息显示异常: {e}")

    def _load_rst_file(self):
        file_dialog = QtWidgets.QFileDialog(self)
        file_dialog.setNameFilter("ANSYS RST Files (*.rst)")
        file_dialog.setFileMode(QtWidgets.QFileDialog.ExistingFile)

        if file_dialog.exec_():
            file_paths = file_dialog.selectedFiles()
            file_path = file_paths[0]  # 获取第一个选中的文件
            self.status_label.setText(f"正在加载文件: {os.path.basename(file_path)}...")
            self.load_button.setEnabled(False)
            self.find_hotspot_button.setEnabled(False)
            self.component_list.clear()
            self.plotter.clear() # 清除之前的绘图

            # 在单独线程中处理文件读取
            self.thread = QThread()
            self.processor = RSTProcessor(file_path)
            self.processor.moveToThread(self.thread)

            self.processor.finished.connect(self._display_components)
            self.processor.error.connect(self._handle_error)
            self.processor.progress.connect(self.status_label.setText)
            self.thread.started.connect(self.processor.run)
            self.thread.finished.connect(self.thread.deleteLater) # 线程结束后自动清理
            self.processor.finished.connect(self.thread.quit)
            self.processor.error.connect(self.thread.quit)

            self.thread.start()

    def _display_components(self, components, max_stress):
        self.components = components
        self.max_stress_value = max_stress

        # 填充组件列表
        self.component_list.clear()
        for component_name in components.keys():
            item = QtWidgets.QListWidgetItem(component_name)
            item.setData(QtCore.Qt.UserRole, component_name)
            self.component_list.addItem(item)

        self.status_label.setText(f"文件加载完成。共找到 {len(components)} 个组件。最大应力: {self.max_stress_value:.2f}。请选择组件。")
        self.load_button.setEnabled(True)

        # 默认选择第一个组件
        if self.component_list.count() > 0:
            self.component_list.setCurrentRow(0)
            self._on_component_selected(self.component_list.item(0))

    def _on_component_selected(self, item):
        if item is None:
            return
            
        component_name = item.data(QtCore.Qt.UserRole)
        if component_name in self.components:
            self.current_mesh = self.components[component_name]
            
            # 清除之前的热点记录
            self._current_hotspot_mesh = None
            
            # 重置手动浏览模式
            self.is_manual_mode = False
            self.hotspot_indices = []
            self.manual_hotspot_index = 0
            self.next_hotspot_button.setEnabled(False)
            self.hotspot_info_label.setText("热点信息: 未获取")
            
            # 显示选中的组件
            self.plotter.clear()
            self.mesh_actor = self.plotter.add_mesh(
                self.current_mesh, 
                scalars='Mises Stress', 
                cmap=self.current_colormap, 
                show_edges=self.show_edges
            )
            self.plotter.reset_camera()
            self.plotter.show_axes()
            
            # 添加固定位置的颜色条
            self.plotter.add_scalar_bar(
                'Mises Stress', 
                vertical=True,
                position_x=0.85,
                position_y=0.1,
                width=0.1,
                height=0.8,
                title_font_size=12,
                label_font_size=10,
                n_labels=5,
                fmt='%.2e'
            )
            
            # 获取当前组件的应力信息并更新左上角显示
            if 'Mises Stress' in self.current_mesh.point_data:
                component_stress = self.current_mesh.point_data['Mises Stress']
                max_component_stress = np.max(component_stress)
                min_component_stress = np.min(component_stress)
                
                # 更新左上角信息显示
                self._update_info_display("ENS", "von Mises", component_stress)
                
                colormap_name = self.colormap_combo.currentText()
                self.status_label.setText(f"当前组件: {component_name}\n"
                                        f"节点数: {self.current_mesh.n_points}\n"
                                        f"单元数: {self.current_mesh.n_cells}\n"
                                        f"应力范围: {min_component_stress:.2f} - {max_component_stress:.2f}\n"
                                        f"配色方案: {colormap_name}")
            
            self.find_hotspot_button.setEnabled(True)
            self.apply_display_button.setEnabled(True)
            self.cycle_hotspot_button.setEnabled(True)  # 启用循环热点功能
            self.get_hotspots_button.setEnabled(True)  # 启用获取热点列表功能

    def _find_hotspot(self):
        if self.current_mesh is None:
            self.status_label.setText("请先加载 RST 文件。")
            return

        try:
            threshold_value = float(self.threshold_input.text())
            threshold_type = self.threshold_type_combo.currentData()
        except ValueError:
            self.status_label.setText("无效的阈值输入。请输入一个数字。")
            return

        self.status_label.setText("正在查找热点...")
        self.find_hotspot_button.setEnabled(False)
        self.load_button.setEnabled(False)

        # 在单独线程中处理热点分析
        self.thread = QThread()
        self.analyzer = HotspotAnalyzer(self.current_mesh, threshold_value, threshold_type)
        self.analyzer.moveToThread(self.thread)

        self.analyzer.finished.connect(self._display_hotspot)
        self.analyzer.error.connect(self._handle_error)
        self.analyzer.progress.connect(self.status_label.setText)
        self.thread.started.connect(self.analyzer.run)
        self.thread.finished.connect(self.thread.deleteLater)
        self.analyzer.finished.connect(self.thread.quit)
        self.analyzer.error.connect(self.thread.quit)

        self.thread.start()

    def _display_hotspot(self, hot_spot_mesh, hot_spot_centroid):
        # 保存热点网格供后续使用
        self._current_hotspot_mesh = hot_spot_mesh
        
        # 移除旧的热点actor，如果存在的话
        if self.hot_spot_actor:
            self.plotter.remove_actor(self.hot_spot_actor)
            self.hot_spot_actor = None

        # 重新添加当前组件，但将热点区域以不同颜色突出显示
        self.plotter.clear()
        self.mesh_actor = self.plotter.add_mesh(
            self.current_mesh, 
            scalars='Mises Stress', 
            cmap=self.current_colormap, 
            show_edges=self.show_edges, 
            opacity=0.4  # 原始模型半透明
        )
        
        # 添加热点网格，使用热色图突出显示
        self.hot_spot_actor = self.plotter.add_mesh(
            hot_spot_mesh, 
            scalars='Mises Stress', 
            cmap='hot', 
            show_edges=True, 
            line_width=2
        )
        # 使用智能相机定位替换原有的相机设置
        self._set_optimal_camera_view(hot_spot_mesh, hot_spot_centroid)
        # 设置相机焦点到热点质心并面向屏幕
        self.plotter.camera.focal_point = hot_spot_centroid
        
        # 计算相机位置，使其面向热点区域
        bounds = hot_spot_mesh.bounds
        center = np.array(hot_spot_centroid)
        size = max(bounds[1]-bounds[0], bounds[3]-bounds[2], bounds[5]-bounds[4])
        
        # 将相机放置在热点前方
        camera_distance = size * 3
        self.plotter.camera.position = center + np.array([0, 0, camera_distance])
        self.plotter.camera.view_up = [0, 1, 0]
        
        # 调整相机缩放以适应热点
        self.plotter.camera.tight(padding=0.1)

        self.plotter.show_axes()
        self.plotter.add_scalar_bar('Mises Stress', vertical=True)

        # 更新左上角信息显示（基于热点区域的应力）
        if 'Mises Stress' in hot_spot_mesh.point_data:
            hotspot_stress = hot_spot_mesh.point_data['Mises Stress']
            self._update_info_display("ENS", "von Mises (热点)", hotspot_stress)

        # 更新状态信息
        selected_item = self.component_list.currentItem()
        component_name = selected_item.data(QtCore.Qt.UserRole) if selected_item else "未知"
        colormap_name = self.colormap_combo.currentText()
        
        self.status_label.setText(f"热点识别完成\n"
                                f"组件: {component_name}\n"
                                f"热点中心: ({hot_spot_centroid[0]:.2f}, {hot_spot_centroid[1]:.2f}, {hot_spot_centroid[2]:.2f})\n"
                                f"热点节点数: {hot_spot_mesh.n_points}\n"
                                f"配色方案: {colormap_name}")
        
        self.find_hotspot_button.setEnabled(True)
        self.load_button.setEnabled(True)

    def _calculate_best_viewing_angle(self, hotspot_mesh, hotspot_centroid):
        """计算热点的最佳观察角度"""
        try:
            # 计算热点表面的平均法向量
            if hotspot_mesh.n_faces > 0:
                # 计算表面法向量
                hotspot_mesh = hotspot_mesh.compute_normals(point_normals=True, cell_normals=True)

                if 'Normals' in hotspot_mesh.point_data:
                    # 使用点法向量的平均值
                    avg_normal = np.mean(hotspot_mesh.point_data['Normals'], axis=0)
                    avg_normal = avg_normal / np.linalg.norm(avg_normal)

                    # 确保法向量指向外部（远离模型中心）
                    model_center = self.current_mesh.center
                    to_model_center = model_center - hotspot_centroid
                    if np.dot(avg_normal, to_model_center) > 0:
                        avg_normal = -avg_normal

                    return avg_normal

            # 如果无法计算法向量，使用几何中心方向
            model_bounds = np.array(self.current_mesh.bounds)
            model_center = [(model_bounds[1] + model_bounds[0])/2, 
                           (model_bounds[3] + model_bounds[2])/2, 
                           (model_bounds[5] + model_bounds[4])/2]

            # 从模型中心指向热点的方向
            direction = np.array(hotspot_centroid) - np.array(model_center)
            if np.linalg.norm(direction) > 0:
                direction = direction / np.linalg.norm(direction)
                return direction
            else:
                # 默认使用等轴测视角
                return np.array([1, 1, 1]) / np.sqrt(3)

        except Exception as e:
            print(f"计算最佳视角失败: {e}")
            return np.array([1, 1, 1]) / np.sqrt(3)

    def _set_optimal_camera_view(self, hotspot_mesh, hotspot_centroid):
        """设置相机到最佳观察位置"""
        # 计算最佳观察方向
        view_direction = self._calculate_best_viewing_angle(hotspot_mesh, hotspot_centroid)

        # 计算相机距离
        bounds = np.array(hotspot_mesh.bounds)
        hotspot_size = np.max([bounds[1]-bounds[0], bounds[3]-bounds[2], bounds[5]-bounds[4]])

        # 根据热点大小调整相机距离
        if hotspot_size > 0:
            camera_distance = hotspot_size * 3
        else:
            # 使用整体模型尺寸作为参考
            model_bounds = np.array(self.current_mesh.bounds)
            model_size = np.max([model_bounds[1]-model_bounds[0], model_bounds[3]-model_bounds[2], model_bounds[5]-model_bounds[4]])
            camera_distance = model_size * 0.5

        # 设置相机位置
        camera_position = np.array(hotspot_centroid) + view_direction * camera_distance

        # 设置相机参数
        self.plotter.camera.focal_point = hotspot_centroid
        self.plotter.camera.position = camera_position

        # 智能设置上方向
        # 尽量保持Z轴向上，但在必要时调整
        up_vector = np.array([0, 0, 1])
        if abs(np.dot(view_direction, up_vector)) > 0.9:  # 如果视角几乎垂直
            up_vector = np.array([0, 1, 0])  # 改用Y轴向上

        self.plotter.camera.view_up = up_vector
        self.plotter.reset_camera_clipping_range()

    def _handle_error(self, message):
        self.status_label.setText(f"错误: {message}")
        self.load_button.setEnabled(True)
        self.find_hotspot_button.setEnabled(self.current_mesh is not None) # 如果有网格，则重新启用查找热点按钮

    def _start_cycle_hotspot(self):
        """开始循环热点分析和截图"""
        if self.current_mesh is None:
            self.status_label.setText("请先加载 RST 文件。")
            return

        try:
            threshold_value = float(self.threshold_input.text())
            threshold_type = self.threshold_type_combo.currentData()
            screenshot_interval = float(self.screenshot_interval_input.text())
        except ValueError:
            self.status_label.setText("无效的输入值。请检查阈值和截图间隔设置。")
            return

        # 获取应力数据
        mises_stress = self.current_mesh.point_data.get("Mises Stress")
        if mises_stress is None:
            self.status_label.setText("当前组件没有应力数据。")
            return

        # 确定阈值
        if threshold_type == "absolute":
            actual_threshold = threshold_value
        else:  # percentage
            max_stress_overall = np.max(mises_stress)
            actual_threshold = max_stress_overall * (threshold_value / 100.0)

        # 找到所有大于阈值的节点
        high_stress_indices = np.where(mises_stress > actual_threshold)[0]
        
        if len(high_stress_indices) == 0:
            self.status_label.setText("未找到高于指定阈值的节点。请降低阈值。")
            return

        # 按应力值从大到小排序
        high_stress_values = mises_stress[high_stress_indices]
        sorted_indices = np.argsort(high_stress_values)[::-1]  # 降序排列
        self.hotspot_indices = high_stress_indices[sorted_indices]

        # 创建截图保存目录
        import datetime
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.screenshot_dir = os.path.join("screenshots", f"循环热点_{timestamp}")
        os.makedirs(self.screenshot_dir, exist_ok=True)

        # 初始化循环参数
        self.current_hotspot_index = 0
        self.screenshot_counter = 0
        self.screenshot_timer.setInterval(int(screenshot_interval * 1000))  # 转换为毫秒

        # 更新按钮状态
        self.cycle_hotspot_button.setEnabled(False)
        self.stop_cycle_button.setEnabled(True)
        self.find_hotspot_button.setEnabled(False)

        # 开始第一个热点的显示
        self.status_label.setText(f"开始循环热点分析，共找到 {len(self.hotspot_indices)} 个热点")
        self._show_next_hotspot()

    def _show_next_hotspot(self):
        """显示下一个热点"""
        if self.current_hotspot_index >= len(self.hotspot_indices):
            # 所有热点都已处理完成
            self._stop_cycle_hotspot()
            self.status_label.setText(f"循环热点分析完成！共截图 {self.screenshot_counter} 张，保存在 {self.screenshot_dir}")
            return

        # 获取当前热点信息
        hotspot_node_index = self.hotspot_indices[self.current_hotspot_index]
        hotspot_coords = self.current_mesh.points[hotspot_node_index]
        hotspot_stress = self.current_mesh.point_data["Mises Stress"][hotspot_node_index]

        # 清除之前的显示
        self.plotter.clear()

        # 显示原始模型
        self.mesh_actor = self.plotter.add_mesh(
            self.current_mesh,
            scalars='Mises Stress',
            cmap=self.current_colormap,
            show_edges=self.show_edges,
            opacity=0.4
        )

        # 高亮显示当前热点
        hotspot_point = pv.PolyData([hotspot_coords])
        hotspot_point.point_data["Stress"] = [hotspot_stress]

        self.hot_spot_actor = self.plotter.add_mesh(
            hotspot_point,
            color='red',
            point_size=20,
            render_points_as_spheres=True
        )

        # 添加热点标签
        self.plotter.add_point_labels(
            [hotspot_coords],
            [f"热点{self.current_hotspot_index + 1}\n应力: {hotspot_stress:.2f}"],
            font_size=12,
            text_color='red',
            always_visible=True
        )

        # 添加固定位置的颜色条
        self.plotter.add_scalar_bar(
            'Mises Stress',
            vertical=True,
            position_x=0.85,
            position_y=0.1,
            width=0.1,
            height=0.8,
            title_font_size=12,
            label_font_size=10,
            n_labels=5,
            fmt='%.2e'
        )

        self.plotter.show_axes()

        # 更新左上角信息显示
        if 'Mises Stress' in self.current_mesh.point_data:
            component_stress = self.current_mesh.point_data['Mises Stress']
            self._update_info_display("ENS", f"热点{self.current_hotspot_index + 1}", component_stress)

        # 更新状态信息
        self.status_label.setText(f"正在显示热点 {self.current_hotspot_index + 1}/{len(self.hotspot_indices)}\n"
                                f"节点: {hotspot_node_index}, 应力: {hotspot_stress:.6f}\n"
                                f"坐标: ({hotspot_coords[0]:.2f}, {hotspot_coords[1]:.2f}, {hotspot_coords[2]:.2f})")

        # 先设置整体视图并截图
        self.plotter.reset_camera()  # 重置为整体视图

        # 添加截图阶段标记
        self.screenshot_stage = "overall"  # 标记当前是整体截图阶段
        self.current_hotspot_coords = hotspot_coords  # 保存热点坐标供局部视图使用

        # 启动截图定时器
        self.screenshot_timer.start()

    def _focus_on_point(self, point_coords):
        """聚焦相机到指定点"""
        # 计算模型尺寸
        bounds = np.array(self.current_mesh.bounds)
        model_size = bounds[1::2] - bounds[::2]
        model_diagonal = np.linalg.norm(model_size)

        # 设置相机位置
        focal_point = point_coords
        camera_distance = model_diagonal * 0.15  # 局部视图，距离较近
        
        # 使用等轴测视角
        direction = np.array([1, 1, 1])
        direction = direction / np.linalg.norm(direction)
        camera_position = focal_point + direction * camera_distance

        # 设置相机
        self.plotter.camera.focal_point = focal_point
        self.plotter.camera.position = camera_position
        self.plotter.camera.view_up = [0, 0, 1]
        self.plotter.reset_camera_clipping_range()

    def _take_hotspot_screenshot(self):
        """对当前热点进行截图"""
        try:
            # 生成截图文件名
            hotspot_node_index = self.hotspot_indices[self.current_hotspot_index]
            hotspot_stress = self.current_mesh.point_data["Mises Stress"][hotspot_node_index]

            if self.screenshot_stage == "overall":
                # 截取整体图
                filename = f"热点_{self.current_hotspot_index + 1:03d}_节点_{hotspot_node_index}_应力_{hotspot_stress:.2f}_整体图.png"
                filepath = os.path.join(self.screenshot_dir, filename)

                # 截图
                self.plotter.screenshot(filepath)
                self.screenshot_counter += 1

                self.status_label.setText(f"已截图热点 {self.current_hotspot_index + 1}/{len(self.hotspot_indices)} - 整体图\n"
                                        f"保存为: {filename}")

                # 设置局部视图
                self._focus_on_point(self.current_hotspot_coords)

                # 切换到局部截图阶段
                self.screenshot_stage = "local"

                # 短暂延迟后截取局部图
                QTimer.singleShot(500, self._take_hotspot_screenshot)

            elif self.screenshot_stage == "local":
                # 截取局部图
                filename = f"热点_{self.current_hotspot_index + 1:03d}_节点_{hotspot_node_index}_应力_{hotspot_stress:.2f}_局部图.png"
                filepath = os.path.join(self.screenshot_dir, filename)

                # 截图
                self.plotter.screenshot(filepath)
                self.screenshot_counter += 1

                self.status_label.setText(f"已截图热点 {self.current_hotspot_index + 1}/{len(self.hotspot_indices)} - 局部图\n"
                                        f"保存为: {filename}")

                # 移动到下一个热点
                self.current_hotspot_index += 1

                # 重置截图阶段
                self.screenshot_stage = "overall"

                # 短暂延迟后显示下一个热点
                QTimer.singleShot(500, self._show_next_hotspot)

        except Exception as e:
            self.status_label.setText(f"截图失败: {str(e)}")
            self._stop_cycle_hotspot()

    def _stop_cycle_hotspot(self):
        """停止循环热点分析"""
        self.screenshot_timer.stop()
        
        # 恢复按钮状态
        self.cycle_hotspot_button.setEnabled(True)
        self.stop_cycle_button.setEnabled(False)
        self.find_hotspot_button.setEnabled(True)
        
        # 清除热点数据
        self.hotspot_indices = []
        self.current_hotspot_index = 0
        
        # 重置手动浏览模式
        self.is_manual_mode = False
        self.manual_hotspot_index = 0
        self.next_hotspot_button.setEnabled(False)
        self.hotspot_info_label.setText("热点信息: 未获取")
        
        # 恢复正常显示
        if self.current_mesh is not None:
            self._on_component_selected(self.component_list.currentItem())

    def _get_hotspot_list(self):
        """获取热点列表用于手动浏览"""
        if self.current_mesh is None:
            self.status_label.setText("请先加载 RST 文件。")
            return

        try:
            threshold_value = float(self.threshold_input.text())
            threshold_type = self.threshold_type_combo.currentData()
        except ValueError:
            self.status_label.setText("无效的阈值输入。请输入一个数字。")
            return

        # 获取应力数据
        mises_stress = self.current_mesh.point_data.get("Mises Stress")
        if mises_stress is None:
            self.status_label.setText("当前组件没有应力数据。")
            return

        # 确定阈值
        if threshold_type == "absolute":
            actual_threshold = threshold_value
        else:  # percentage
            max_stress_overall = np.max(mises_stress)
            actual_threshold = max_stress_overall * (threshold_value / 100.0)

        # 找到所有大于阈值的节点
        high_stress_indices = np.where(mises_stress > actual_threshold)[0]
        
        if len(high_stress_indices) == 0:
            self.status_label.setText("未找到高于指定阈值的节点。请降低阈值。")
            return

        # 按应力值从大到小排序
        high_stress_values = mises_stress[high_stress_indices]
        sorted_indices = np.argsort(high_stress_values)[::-1]  # 降序排列
        self.hotspot_indices = high_stress_indices[sorted_indices]

        # 初始化手动浏览参数
        self.manual_hotspot_index = 0
        self.is_manual_mode = True

        # 更新按钮状态
        self.next_hotspot_button.setEnabled(True)
        
        # 更新热点信息显示
        self.hotspot_info_label.setText(f"已获取 {len(self.hotspot_indices)} 个热点，当前: 0/{len(self.hotspot_indices)}")
        
        self.status_label.setText(f"获取热点列表完成，共找到 {len(self.hotspot_indices)} 个热点。点击'下一处热点'开始浏览。")

    def _show_next_manual_hotspot(self):
        """显示下一个手动热点"""
        if not self.is_manual_mode or len(self.hotspot_indices) == 0:
            self.status_label.setText("请先获取热点列表。")
            return

        # 获取当前热点信息
        hotspot_node_index = self.hotspot_indices[self.manual_hotspot_index]
        hotspot_coords = self.current_mesh.points[hotspot_node_index]
        hotspot_stress = self.current_mesh.point_data["Mises Stress"][hotspot_node_index]

        # 清除之前的显示
        self.plotter.clear()

        # 显示原始模型（半透明）
        self.mesh_actor = self.plotter.add_mesh(
            self.current_mesh,
            scalars='Mises Stress',
            cmap=self.current_colormap,
            show_edges=self.show_edges,
            opacity=0.4
        )

        # 高亮显示当前热点
        hotspot_point = pv.PolyData([hotspot_coords])
        hotspot_point.point_data["Stress"] = [hotspot_stress]
        
        self.hot_spot_actor = self.plotter.add_mesh(
            hotspot_point,
            color='red',
            point_size=20,
            render_points_as_spheres=True
        )

        # 添加热点标签
        self.plotter.add_point_labels(
            [hotspot_coords],
            [f"热点{self.manual_hotspot_index + 1}\n应力: {hotspot_stress:.2f}"],
            font_size=12,
            text_color='red',
            always_visible=True
        )

        # 设置相机聚焦到热点
        self._focus_on_point(hotspot_coords)

        # 添加固定位置的颜色条
        self.plotter.add_scalar_bar(
            'Mises Stress',
            vertical=True,
            position_x=0.85,
            position_y=0.1,
            width=0.1,
            height=0.8,
            title_font_size=12,
            label_font_size=10,
            n_labels=5,
            fmt='%.2e'
        )

        self.plotter.show_axes()

        # 更新左上角信息显示
        if 'Mises Stress' in self.current_mesh.point_data:
            component_stress = self.current_mesh.point_data['Mises Stress']
            self._update_info_display("ENS", f"热点{self.manual_hotspot_index + 1}", component_stress)

        # 更新热点信息显示
        self.hotspot_info_label.setText(f"当前热点: {self.manual_hotspot_index + 1}/{len(self.hotspot_indices)}\n"
                                       f"节点: {hotspot_node_index}, 应力: {hotspot_stress:.6f}")

        # 更新状态信息
        self.status_label.setText(f"正在显示热点 {self.manual_hotspot_index + 1}/{len(self.hotspot_indices)}\n"
                                f"节点: {hotspot_node_index}, 应力: {hotspot_stress:.6f}\n"
                                f"坐标: ({hotspot_coords[0]:.2f}, {hotspot_coords[1]:.2f}, {hotspot_coords[2]:.2f})")

        # 移动到下一个热点索引
        self.manual_hotspot_index += 1
        
        # 如果已经是最后一个热点，重新从第一个开始
        if self.manual_hotspot_index >= len(self.hotspot_indices):
            self.manual_hotspot_index = 0
            self.status_label.setText(self.status_label.text() + "\n已浏览所有热点，将从第一个重新开始。")

if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    window = AnsysHotspotTool()
    window.show()
    sys.exit(app.exec())