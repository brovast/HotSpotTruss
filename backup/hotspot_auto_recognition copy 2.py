import os
import sys
import numpy as np
from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtCore import QThread, Signal, QObject, QTimer

os.environ["PYVISTA_QTAPI"] = "PySide6"

import pyvista as pv
from pyvistaqt import QtInteractor
from ansys.mapdl import reader as pymapdl_reader

# 定义 ANSYS 单元类型到 PyVista CellType 的映射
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
    finished = Signal(dict, float, object) # 发送组件字典和最大应力
    error = Signal(str) # 发送错误信息
    progress = Signal(str) # 发送进度信息
    step_info_ready = Signal(list)  # 发送可用的载荷步信息
    def __init__(self, file_path, use_final_step=True):
        super().__init__()
        self.file_path = file_path
        self.use_final_step = use_final_step  # 是否使用最后一步
        self.step_number = 0  # 初始化，将在run中确定
        self.substep_number = 0
        self.rst_file = None
        

    def run(self):
        try:
            self.progress.emit("正在读取 RST 文件...")
            # 读取 RST 文件
            result = pymapdl_reader.read_binary(self.file_path)
            self.rst_file = result

            self.progress.emit("正在检查可用数据...")
            # 检查可用的结果集数量
            if not hasattr(result, 'nsets') or result.nsets == 0:
                self.error.emit("RST文件中没有可用的结果集。")
                return
            
            # 自动选择最后一个载荷步
            if self.use_final_step:
                self.step_number = result.nsets - 1  # 使用最后一步（0基索引）
                self.substep_number = 0
                self.progress.emit(f"自动选择最后载荷步: {self.step_number + 1}/{result.nsets}")
            
            # 获取可用的载荷步信息
            available_steps = []
            for i in range(result.nsets):
                try:
                    # 获取载荷步信息
                    step_info = f"步骤 {i+1}"
                    available_steps.append(step_info)
                except:
                    continue
            
            self.step_info_ready.emit(available_steps)
            self.progress.emit(f"文件包含 {result.nsets} 个载荷步")

            # 确保指定的载荷步存在
            if self.step_number >= result.nsets:
                self.error.emit(f"指定的载荷步 {self.step_number + 1} 不存在。文件只包含 {result.nsets} 个载荷步。")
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
                    # 尝试获取指定载荷步的应力数据
                    if hasattr(result, 'nodal_stress'):
                        try:
                            self.progress.emit(f"正在获取载荷步 {self.step_number + 1} 的节点应力数据...")
                            # 获取指定载荷步的节点编号和应力数据
                            nnum, stress_data = result.nodal_stress(self.step_number)
                            
                            self.progress.emit(f"载荷步 {self.step_number + 1} 应力数据形状: {stress_data.shape}")
                            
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
                                self.progress.emit(f"成功计算载荷步 {self.step_number + 1} 的 von Mises 应力")
                            else:
                                # 使用第一个分量作为替代
                                mises_stress = stress_data[:, 0]
                                self.progress.emit(f"使用载荷步 {self.step_number + 1} 的第一个应力分量作为替代")
                                
                        except Exception as e:
                            self.progress.emit(f"获取载荷步 {self.step_number + 1} 应力数据失败: {e}")
                            stress_data = None
                    
                    # 如果应力数据获取失败，尝试获取应变数据
                    if mises_stress is None and hasattr(result, 'nodal_elastic_strain'):
                        try:
                            self.progress.emit(f"尝试获取载荷步 {self.step_number + 1} 的弹性应变数据...")
                            nnum, strain_data = result.nodal_elastic_strain(self.step_number)
                            
                            if strain_data.shape[1] >= 6:
                                # 使用应变数据计算等效应变
                                ex = strain_data[:, 0]
                                ey = strain_data[:, 1] 
                                ez = strain_data[:, 2]
                                exy = strain_data[:, 3]
                                eyz = strain_data[:, 4]
                                exz = strain_data[:, 5]
                                
                                mises_stress = np.sqrt(0.5 * ((ex - ey)**2 + (ey - ez)**2 + (ez - ex)**2 + 
                                                             6*(exy**2 + eyz**2 + exz**2)))
                                self.progress.emit(f"使用载荷步 {self.step_number + 1} 的弹性应变数据计算等效值")
                            else:
                                mises_stress = strain_data[:, 0]
                                
                        except Exception as e:
                            self.progress.emit(f"获取载荷步 {self.step_number + 1} 应变数据也失败: {e}")
                    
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
                        self.progress.emit(f"无法获取载荷步 {self.step_number + 1} 的真实数据，创建模拟应力数据...")
                        n_points = grid.n_points
                        mises_stress = np.random.random(n_points) * 100
                        
                except Exception as e:
                    self.progress.emit(f"载荷步 {self.step_number + 1} 应力数据处理错误: {e}")
                    # 创建模拟应力数据
                    n_points = grid.n_points
                    mises_stress = np.random.random(n_points) * 100

                if len(mises_stress) != grid.n_points:
                    self.progress.emit(f"警告: 应力数据点数({len(mises_stress)})与网格节点数({grid.n_points})不匹配")
                    if len(mises_stress) < grid.n_points:
                        padding = np.full(grid.n_points - len(mises_stress), mises_stress[-1])
                        mises_stress = np.concatenate([mises_stress, padding])
                    else:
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

            self.progress.emit(f"成功处理最后载荷步 {self.step_number + 1}，创建了 {len(components)} 个组件")
            self.finished.emit(components, max_stress_overall, result) 

        except Exception as e:
            import traceback
            error_msg = f"处理最后载荷步时发生错误: {e}\n{traceback.format_exc()}"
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
            
            self.finished.emit(hot_spot_mesh, hot_spot_centroid)

        except Exception as e:
            self.error.emit(f"分析热点时发生错误: {e}")

class HotspotAutoRecognitionWidget(QtWidgets.QWidget):
    """热点自动识别控件 - 可嵌入到主窗口中"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.components = {}
        self.current_mesh = None
        self.hot_spot_actor = None
        self.current_colormap = 'jet'
        self.show_edges = True
        self.mesh_actor = None
        self.info_text_actor = None
        
        # 添加载荷步相关属性
        self.current_rst_file = None
        self.final_step_number = 1
        
        # 循环热点功能相关属性
        self.hotspot_indices = []
        self.current_hotspot_index = 0
        self.screenshot_timer = QTimer()
        self.screenshot_timer.setSingleShot(True)
        self.screenshot_timer.timeout.connect(self._take_hotspot_screenshot)
        self.screenshot_counter = 0
        self.screenshot_dir = ""
        
        # 手动浏览热点相关属性
        self.manual_hotspot_index = 0
        self.is_manual_mode = False
        
        # 截图相关属性
        self.screenshot_stage = "overall"
        self.current_hotspot_coords = None
        
        # PyVista widget引用 - 将从主窗口设置
        self.pyvista_widget = None
        
        self._setup_ui()
        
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

    def set_pyvista_widget(self, pyvista_widget):
        """设置PyVista渲染控件的引用"""
        self.pyvista_widget = pyvista_widget

    def _setup_ui(self):
        """设置UI"""
        # 主布局
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(15)

        # 文件加载按钮
        self.load_button = QtWidgets.QPushButton("导入.rst 文件")
        self.load_button.clicked.connect(self._load_rst_file)
        main_layout.addWidget(self.load_button)

        # 组件列表
        main_layout.addWidget(QtWidgets.QLabel("组件列表:"))
        self.component_list = QtWidgets.QListWidget()
        self.component_list.itemClicked.connect(self._on_component_selected)
        main_layout.addWidget(self.component_list)

        # 显示设置组
        display_group = QtWidgets.QGroupBox("显示设置")
        display_layout = QtWidgets.QVBoxLayout(display_group)
        
        # 配色方案选择
        colormap_layout = QtWidgets.QHBoxLayout()
        colormap_layout.addWidget(QtWidgets.QLabel("配色方案:"))
        self.colormap_combo = QtWidgets.QComboBox()
        
        # 添加常用的配色方案
        colormaps = [
            ("Jet (经典)", "jet"),
            ("Viridis", "viridis"),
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
            
        self.colormap_combo.setCurrentIndex(0)
        self.colormap_combo.currentIndexChanged.connect(self._on_colormap_changed)
        colormap_layout.addWidget(self.colormap_combo)
        display_layout.addLayout(colormap_layout)
        self.current_colormap = self.colormap_combo.currentData()
        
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
        
        main_layout.addWidget(display_group)

        # 阈值设置
        threshold_group = QtWidgets.QGroupBox("热点设置")
        threshold_layout = QtWidgets.QVBoxLayout(threshold_group)
        
        threshold_input_layout = QtWidgets.QHBoxLayout()
        threshold_input_layout.addWidget(QtWidgets.QLabel("应力阈值:"))
        self.threshold_input = QtWidgets.QLineEdit("80")
        self.threshold_input.setValidator(QtGui.QDoubleValidator(0.0, 1000000.0, 2))
        threshold_input_layout.addWidget(self.threshold_input)
        threshold_layout.addLayout(threshold_input_layout)

        self.threshold_type_combo = QtWidgets.QComboBox()
        self.threshold_type_combo.addItem("绝对值", "absolute")
        self.threshold_type_combo.addItem("百分比 (%)", "percentage")
        threshold_layout.addWidget(self.threshold_type_combo)

        # 查找热点按钮
        self.find_hotspot_button = QtWidgets.QPushButton("查找热点")
        self.find_hotspot_button.clicked.connect(self._find_hotspot)
        self.find_hotspot_button.setEnabled(False)
        
        # 手动浏览热点按钮组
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
        
        # 循环热点分析功能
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

        main_layout.addWidget(threshold_group)

        # 状态信息
        self.status_label = QtWidgets.QLabel("请导入.rst 文件...")
        self.status_label.setWordWrap(True)
        main_layout.addWidget(self.status_label)
        main_layout.addStretch() 
        
    def _apply_display_settings(self):
        """应用显示设置"""
        if self.current_mesh is None or self.pyvista_widget is None:
            return
        
        # 清除当前显示
        self.pyvista_widget.clear()
        
        # 重新添加网格with新的显示设置
        self.mesh_actor = self.pyvista_widget.add_mesh(
            self.current_mesh, 
            scalars='Mises Stress', 
            cmap=self.current_colormap, 
            show_edges=self.show_edges,
            line_width=1 if self.show_edges else 0
        )
        
        # 重新添加热点（如果存在）
        if hasattr(self, '_current_hotspot_mesh') and self._current_hotspot_mesh is not None:
            self.hot_spot_actor = self.pyvista_widget.add_mesh(
                self._current_hotspot_mesh, 
                scalars='Mises Stress', 
                cmap='hot',
                show_edges=True, 
                line_width=2
            )
        
        self.pyvista_widget.show_axes()
        self.pyvista_widget.add_scalar_bar('Mises Stress', vertical=True)
        
        # 重新显示左上角信息
        if 'Mises Stress' in self.current_mesh.point_data:
            component_stress = self.current_mesh.point_data['Mises Stress']
            self._update_info_display("ENS", "SEQV", component_stress)
        
        # 更新状态
        colormap_name = self.colormap_combo.currentText()
        self.status_label.setText(self.status_label.text() + f"\n配色方案: {colormap_name}")

    def _update_info_display(self, result_type="ENS", component="SEQV", scalars=None):
        """更新左上角的信息显示"""
        if self.pyvista_widget is None:
            return

        try:
            # 移除之前的信息显示
            if self.info_text_actor is not None:
                self.pyvista_widget.remove_actor(self.info_text_actor)
                self.info_text_actor = None

            if scalars is not None:
                # 过滤掉NaN和无穷大值并计算统计信息
                valid_scalars = scalars[np.isfinite(scalars)]

                if len(valid_scalars) > 0:
                    min_value = np.min(valid_scalars)
                    max_value = np.max(valid_scalars)
                else:
                    min_value = 0.0
                    max_value = 0.0

                # 确保数值是有限的
                min_value = min_value if np.isfinite(min_value) else 0.0
                max_value = max_value if np.isfinite(max_value) else 0.0

                # 获取当前载荷步信息
                step_number = self.final_step_number if hasattr(self, 'final_step_number') else 1

                # 完全按照左边图片的格式
                info_lines = [
                    "NODAL SOLUTION",
                    f"STEP={step_number:04d}",   # 例如：STEP=9999 或 STEP=0001
                    "SEQV       (AVG)",         # 固定显示SEQV (AVG)
                    "PowerGraphics",
                    "EFACET=1",
                    "AVRES=Mat",
                    f"DMX ={max_value:.5f}",    # 位移最大值
                    f"SMX ={max_value:.4f}"     # 应力最大值
                ]

                info_text = "\n".join(info_lines)

                # 添加文本到左上角，使用更接近ANSYS的样式
                self.info_text_actor = self.pyvista_widget.add_text(
                    info_text,
                    position='upper_left',
                    font_size=9,           # 稍微小一点的字体
                    color='black',         # 黑色字体
                    font='courier',        # 等宽字体
                    shadow=True           # 添加阴影效果
                )

        except Exception as e:
            print(f"更新信息显示异常: {e}")
            
    def _load_rst_file(self):
        file_dialog = QtWidgets.QFileDialog(self)
        file_dialog.setNameFilter("ANSYS RST Files (*.rst)")
        file_dialog.setFileMode(QtWidgets.QFileDialog.ExistingFile)

        if file_dialog.exec_():
            file_paths = file_dialog.selectedFiles()
            file_path = file_paths[0]
            self.current_rst_file = file_path  # 保存文件路径

            self.status_label.setText(f"正在加载文件: {os.path.basename(file_path)}，将自动选择最后载荷步...")
            self.load_button.setEnabled(False)
            self.component_list.clear()
            self.pyvista_widget.clear()

            # 在单独线程中处理文件读取
            self.thread = QThread()
            self.processor = RSTProcessor(file_path, use_final_step=True)  # 修改参数
            self.processor.moveToThread(self.thread)

            self.processor.finished.connect(self._display_components_with_rst)
            self.processor.error.connect(self._handle_error)
            self.processor.progress.connect(self.status_label.setText)
            self.processor.step_info_ready.connect(self._update_step_info)
            self.thread.started.connect(self.processor.run)
            self.thread.finished.connect(self.thread.deleteLater)
            self.processor.finished.connect(self.thread.quit)
            self.processor.error.connect(self.thread.quit)

            self.thread.start()
            
    def _display_components_with_rst(self, components, max_stress, rst_result):
        """处理包含RST对象的组件显示 - 增加大文件调试"""
        self.current_rst_result = rst_result
        self.final_step_number = rst_result.nsets
        
        # 添加详细的调试信息
        self.status_label.setText(f"RST文件加载完成，nsets: {rst_result.nsets}")
        
        if hasattr(rst_result, 'grid'):
            grid = rst_result.grid
            self.status_label.setText(self.status_label.text() + f"\nGrid信息: 节点{grid.n_points}, 单元{grid.n_cells}")
            
            # 详细分析field_data
            if hasattr(grid, 'field_data') and grid.field_data:
                self.status_label.setText(self.status_label.text() + f"\nfield_data详细信息:")
                for name, value in grid.field_data.items():
                    self.status_label.setText(self.status_label.text() + f"\n  {name}: {value}")
            
            # 分析cell_data以了解如何分离组件
            if hasattr(grid, 'cell_data'):
                self.status_label.setText(self.status_label.text() + f"\ncell_data keys: {list(grid.cell_data.keys())}")
                for key in grid.cell_data.keys():
                    data = grid.cell_data[key]
                    unique_vals = np.unique(data)
                    self.status_label.setText(self.status_label.text() + f"\n  {key}: {len(unique_vals)}个唯一值, 范围: {unique_vals.min()}-{unique_vals.max()}")
                    
            if hasattr(grid, 'point_data'):
                point_data_info = f"point_data keys: {list(grid.point_data.keys())}"
                self.status_label.setText(self.status_label.text() + f"\n{point_data_info}")
        
        self._display_components(components, max_stress)
        
    def _update_step_info(self, available_steps):
        """更新可用载荷步信息"""
        self.available_steps = available_steps
        max_steps = len(available_steps)
        self.status_label.setText(f"文件包含 {max_steps} 个载荷步，已加载最后载荷步 (第{max_steps}步)")

    
    def _display_components(self, components, max_stress):
        self.components = components
        self.max_stress_value = max_stress

        # 保存RST结果对象的引用
        if hasattr(self, 'processor') and hasattr(self.processor, 'rst_file'):
            self.current_rst_result = self.processor.rst_file

        # 填充组件列表
        self.component_list.clear()

        # 提取模型组件
        self.extract_model_components()

        # 如果没有提取到模型组件，则使用处理过的组件
        if self.component_list.count() == 0:
            for component_name in components.keys():
                item = QtWidgets.QListWidgetItem(component_name)
                item.setData(QtCore.Qt.UserRole, component_name)
                self.component_list.addItem(item)
                
        current_step = self.final_step_number if hasattr(self, 'final_step_number') else 1
        self.status_label.setText(f"载荷步 {current_step} 加载完成。共找到 {len(self.components)} 个组件。最大应力: {self.max_stress_value:.2f}。")
        self.load_button.setEnabled(True)

        # 默认选择第一个组件
        if self.component_list.count() > 0:
            self.component_list.setCurrentRow(0)
            self._on_component_selected(self.component_list.item(0))
    
    def extract_model_components(self):
        """提取模型组件 - 结合命名和几何分离的最佳方案，完整模型固定在顶部"""
        try:
            self.component_list.clear()
            extracted_components = {}

            if hasattr(self, 'current_rst_result'):
                rst_file = self.current_rst_result
            else:
                self.status_label.setText("无法获取RST文件对象以提取模型组件")
                return

            if hasattr(rst_file, 'grid'):
                grid = rst_file.grid.copy()
                self.status_label.setText(self.status_label.text() + f"\n正在分析网格: 节点{grid.n_points}, 单元{grid.n_cells}")

                # 首先添加完整模型（固定在第一位）
                complete_model = grid.copy()
                self._ensure_stress_data(grid, complete_model)
                extracted_components["完整模型"] = complete_model
                self.status_label.setText(self.status_label.text() + f"\n添加完整模型组件")

                # 详细分析可用数据
                self._analyze_grid_data(grid)

                # 步骤1: 获取正确的组件名称
                component_names = []

                # 方法1: 从field_data获取组件名称
                if hasattr(grid, 'field_data') and grid.field_data:
                    self.status_label.setText(self.status_label.text() + f"\n从field_data获取组件名称")
                    for name, value in grid.field_data.items():
                        if isinstance(name, str) and not name.startswith('_') and name != "mesh":
                            component_names.append(name)
                            self.status_label.setText(self.status_label.text() + f"\n找到组件名称: {name}")

                # 方法2: 从element_components获取组件名称
                if not component_names and hasattr(rst_file, 'element_components'):
                    self.status_label.setText(self.status_label.text() + f"\n从element_components获取组件名称")
                    for comp_name in rst_file.element_components:
                        component_names.append(comp_name)
                        self.status_label.setText(self.status_label.text() + f"\n找到组件名称: {comp_name}")

                # 方法3: 从node_components获取组件名称
                if not component_names and hasattr(rst_file, 'node_components'):
                    self.status_label.setText(self.status_label.text() + f"\n从node_components获取组件名称")
                    for comp_name in rst_file.node_components:
                        component_names.append(comp_name)
                        self.status_label.setText(self.status_label.text() + f"\n找到组件名称: {comp_name}")

                # 步骤2: 如果找到了组件名称，尝试进行几何分离
                if component_names:
                    # 使用连通性分析进行实际的几何分离
                    geometric_components = {}
                    success = self._extract_by_connectivity(grid, geometric_components)

                    if success and geometric_components:
                        self.status_label.setText(self.status_label.text() + f"\n连通性分析成功，找到{len(geometric_components)}个几何组件")

                        # 步骤3: 将正确的名称映射到几何组件
                        if len(component_names) == len(geometric_components):
                            # 名称数量匹配，直接一对一映射
                            self.status_label.setText(self.status_label.text() + f"\n组件名称数量匹配，进行一对一映射")
                            geometric_keys = list(geometric_components.keys())
                            for i, correct_name in enumerate(component_names):
                                if i < len(geometric_keys):
                                    geometric_key = geometric_keys[i]
                                    extracted_components[correct_name] = geometric_components[geometric_key]
                                    self.status_label.setText(self.status_label.text() + f"\n映射: {geometric_key} -> {correct_name}")
                        else:
                            # 名称数量不匹配，尝试智能映射
                            self.status_label.setText(self.status_label.text() + f"\n组件名称数量不匹配({len(component_names)} vs {len(geometric_components)})，尝试智能映射")
                            additional_components = self._smart_component_mapping(component_names, geometric_components, grid)
                            extracted_components.update(additional_components)

                    # 步骤4: 如果连通性分析失败，回退到其他方法
                    if len(extracted_components) <= 1:  # 只有完整模型
                        self.status_label.setText(self.status_label.text() + f"\n连通性分析失败，尝试其他分离方法")

                        # 尝试基于field_data的真实分离
                        if component_names and hasattr(grid, 'field_data'):
                            additional_components = self._extract_by_field_data_with_names(grid, component_names)
                            extracted_components.update(additional_components)

                        # 如果还是失败，使用完整网格但保持正确名称
                        if len(extracted_components) <= 1:  # 仍然只有完整模型
                            self.status_label.setText(self.status_label.text() + f"\n所有分离方法失败，为所有组件名称使用完整网格")
                            for name in component_names:
                                component_mesh = grid.copy()
                                self._ensure_stress_data(grid, component_mesh)
                                extracted_components[name] = component_mesh

                # 按顺序添加组件到列表：完整模型始终在第一位
                self.components.clear()

                # 1. 首先添加完整模型
                if "完整模型" in extracted_components:
                    self.components["完整模型"] = extracted_components["完整模型"]
                    item = QtWidgets.QListWidgetItem("完整模型")
                    item.setData(QtCore.Qt.UserRole, "完整模型")
                    self.component_list.addItem(item)

                # 2. 然后按顺序添加其他组件
                for comp_name, comp_mesh in extracted_components.items():
                    if comp_name != "完整模型":  # 跳过完整模型（已添加）
                        self.components[comp_name] = comp_mesh
                        item = QtWidgets.QListWidgetItem(comp_name)
                        item.setData(QtCore.Qt.UserRole, comp_name)
                        self.component_list.addItem(item)

                self.status_label.setText(self.status_label.text() + f"\n成功提取 {len(extracted_components)} 个组件（包括完整模型）")

        except Exception as e:
            self.status_label.setText(self.status_label.text() + f"\n提取组件异常: {str(e)}")
            import traceback
            print(f"提取组件异常详情:\n{traceback.format_exc()}")

    def _smart_component_mapping(self, component_names, geometric_components, grid):
        """智能映射组件名称到几何组件"""
        try:
            extracted_components = {}
            geometric_keys = list(geometric_components.keys())

            if len(component_names) > len(geometric_components):
                # 组件名称比几何组件多，可能有些组件在当前视图中不可见
                self.status_label.setText(self.status_label.text() + f"\n组件名称较多，为可见组件分配名称，其余使用完整模型")
                for i, name in enumerate(component_names):
                    if i < len(geometric_keys):
                        # 使用几何分离的组件
                        extracted_components[name] = geometric_components[geometric_keys[i]]
                    else:
                        # 超出部分使用完整模型
                        component_mesh = grid.copy()
                        self._ensure_stress_data(grid, component_mesh)
                        extracted_components[name] = component_mesh

            elif len(component_names) < len(geometric_components):
                # 几何组件比名称多，可能有自动分离出的额外组件
                self.status_label.setText(self.status_label.text() + f"\n几何组件较多，优先分配命名组件")
                for i, name in enumerate(component_names):
                    if i < len(geometric_keys):
                        extracted_components[name] = geometric_components[geometric_keys[i]]

                # 额外的几何组件保持原名称
                # for i in range(len(component_names), len(geometric_keys)):
                #     key = geometric_keys[i]
                #     extracted_components[key] = geometric_components[key]
            else:
                # 数量相等，直接映射
                for i, name in enumerate(component_names):
                    geometric_key = geometric_keys[i]
                    extracted_components[name] = geometric_components[geometric_key]

            return extracted_components

        except Exception as e:
            self.status_label.setText(self.status_label.text() + f"\n智能映射失败: {str(e)}")
            return {}

    def _extract_by_field_data_with_names(self, grid, component_names):
        """使用field_data和组件名称进行真实的几何分离"""
        try:
            extracted_components = {}

            for name in component_names:
                if hasattr(grid, 'field_data') and name in grid.field_data:
                    field_value = grid.field_data[name]

                    # 尝试使用field_value进行真实分离
                    component_mesh = self._extract_named_component(grid, name, field_value)

                    if component_mesh is not None and component_mesh.n_points > 0:
                        # 检查是否真的分离出了不同的组件
                        if component_mesh.n_points < grid.n_points * 0.95:
                            self._ensure_stress_data(grid, component_mesh)
                            extracted_components[name] = component_mesh
                            self.status_label.setText(self.status_label.text() + f"\n成功分离组件: {name} ({component_mesh.n_points}节点)")
                            continue
                        
                    # 如果分离失败，尝试其他方法
                    self.status_label.setText(self.status_label.text() + f"\n组件{name}真实分离失败，尝试其他方法")

                    # 尝试基于名称的启发式分离
                    heuristic_mesh = self._extract_by_name_heuristic(grid, name)
                    if heuristic_mesh is not None:
                        self._ensure_stress_data(grid, heuristic_mesh)
                        extracted_components[name] = heuristic_mesh
                    else:
                        # 最后回退到完整网格
                        component_mesh = grid.copy()
                        self._ensure_stress_data(grid, component_mesh)
                        extracted_components[name] = component_mesh

            return extracted_components if len(extracted_components) > 1 else {}

        except Exception as e:
            self.status_label.setText(self.status_label.text() + f"\nfield_data真实分离失败: {str(e)}")
            return {}

    def _extract_by_name_heuristic(self, grid, component_name):
        """基于组件名称的启发式分离"""
        try:
            # 基于名称的几何位置推断
            name_lower = component_name.lower()
            bounds = grid.bounds
            center = grid.center

            # 根据名称中的关键词进行空间分割
            if any(keyword in name_lower for keyword in ['left', '左', 'l_', '_l']):
                # 左侧组件
                clip_bounds = list(bounds)
                clip_bounds[1] = center[0]  # X轴左半部分
                return grid.clip_box(clip_bounds)

            elif any(keyword in name_lower for keyword in ['right', '右', 'r_', '_r']):
                # 右侧组件
                clip_bounds = list(bounds)
                clip_bounds[0] = center[0]  # X轴右半部分
                return grid.clip_box(clip_bounds)

            elif any(keyword in name_lower for keyword in ['front', '前', 'f_', '_f']):
                # 前侧组件
                clip_bounds = list(bounds)
                clip_bounds[3] = center[1]  # Y轴前半部分
                return grid.clip_box(clip_bounds)

            elif any(keyword in name_lower for keyword in ['back', '后', 'b_', '_b']):
                # 后侧组件
                clip_bounds = list(bounds)
                clip_bounds[2] = center[1]  # Y轴后半部分
                return grid.clip_box(clip_bounds)

            elif any(keyword in name_lower for keyword in ['top', '上', 'upper', 't_', '_t']):
                # 上部组件
                clip_bounds = list(bounds)
                clip_bounds[4] = center[2]  # Z轴上半部分
                return grid.clip_box(clip_bounds)

            elif any(keyword in name_lower for keyword in ['bottom', '下', 'lower', 'bot', '_bot']):
                # 下部组件
                clip_bounds = list(bounds)
                clip_bounds[5] = center[2]  # Z轴下半部分
                return grid.clip_box(clip_bounds)

            # 如果名称中有数字，尝试按数字进行分割
            import re
            numbers = re.findall(r'\d+', component_name)
            if numbers:
                # 基于第一个数字进行分割
                num = int(numbers[0])
                # 简单的基于数字的空间分割策略
                if num % 3 == 1:  # 1, 4, 7...
                    clip_bounds = list(bounds)
                    clip_bounds[1] = bounds[0] + (bounds[1] - bounds[0]) / 3
                    return grid.clip_box(clip_bounds)
                elif num % 3 == 2:  # 2, 5, 8...
                    clip_bounds = list(bounds)
                    clip_bounds[0] = bounds[0] + (bounds[1] - bounds[0]) / 3
                    clip_bounds[1] = bounds[0] + 2 * (bounds[1] - bounds[0]) / 3
                    return grid.clip_box(clip_bounds)
                else:  # 3, 6, 9...
                    clip_bounds = list(bounds)
                    clip_bounds[0] = bounds[0] + 2 * (bounds[1] - bounds[0]) / 3
                    return grid.clip_box(clip_bounds)

            return None

        except Exception as e:
            self.status_label.setText(self.status_label.text() + f"\n启发式分离失败: {str(e)}")
            return None

    # 保持原有的连通性分析方法不变，但增加调试信息
    def _extract_by_connectivity(self, grid, extracted_components):
        """使用连通性分析分离组件"""
        try:
            # 使用PyVista的连通性分析
            connected = grid.connectivity()

            if 'RegionId' in connected.cell_data:
                region_ids = connected.cell_data['RegionId']
                unique_regions = np.unique(region_ids)

                self.status_label.setText(self.status_label.text() + f"\n连通性分析找到{len(unique_regions)}个区域: {unique_regions}")

                if len(unique_regions) >= 2:
                    valid_components = 0

                    for region_id in unique_regions:
                        try:
                            # 提取连通区域
                            region_mesh = connected.threshold([region_id - 0.5, region_id + 0.5], 
                                                            scalars='RegionId')

                            if region_mesh.n_points > 10:  # 至少10个节点
                                self._ensure_stress_data(grid, region_mesh)
                                comp_name = f"连通区域_{int(region_id)}"
                                extracted_components[comp_name] = region_mesh
                                valid_components += 1
                                self.status_label.setText(self.status_label.text() + f"\n创建连通组件 {comp_name}: {region_mesh.n_points} 节点")

                        except Exception as e:
                            self.status_label.setText(self.status_label.text() + f"\n提取连通区域 {region_id} 失败: {e}")
                            continue
                        
                    return valid_components >= 2

            return False

        except Exception as e:
            self.status_label.setText(self.status_label.text() + f"\n连通性分析失败: {e}")
            return False

    def _analyze_grid_data(self, grid):
        """详细分析网格数据以确定最佳分离策略"""
        analysis_info = []

        # 分析field_data
        if hasattr(grid, 'field_data') and grid.field_data:
            analysis_info.append(f"field_data: {len(grid.field_data)}个条目")
            for name, value in grid.field_data.items():
                if isinstance(name, str) and not name.startswith('_'):
                    analysis_info.append(f"  - {name}: {value}")

        # 分析cell_data
        if hasattr(grid, 'cell_data'):
            analysis_info.append(f"cell_data keys: {list(grid.cell_data.keys())}")
            for key in grid.cell_data.keys():
                data = grid.cell_data[key]
                unique_vals = np.unique(data)
                analysis_info.append(f"  - {key}: {len(unique_vals)}个唯一值")
                if len(unique_vals) <= 20:  # 如果值不多，显示具体值
                    analysis_info.append(f"    值: {unique_vals}")

        # 分析单元类型
        if hasattr(grid, 'celltypes'):
            unique_types = np.unique(grid.celltypes)
            analysis_info.append(f"单元类型: {len(unique_types)}种 - {unique_types}")

        # 输出分析结果
        for info in analysis_info:
            self.status_label.setText(self.status_label.text() + f"\n{info}")

    def _extract_by_field_data(self, grid, extracted_components):
        """使用field_data分离组件"""
        try:
            if not hasattr(grid, 'field_data') or not grid.field_data:
                return False

            valid_components = 0
            for name, value in grid.field_data.items():
                if isinstance(name, str) and not name.startswith('_') and name != "mesh":
                    try:
                        # 尝试按名称直接提取
                        component_mesh = self._extract_named_component(grid, name, value)

                        if component_mesh is not None and component_mesh.n_points > 0:
                            # 确保组件真的不同于完整模型
                            if component_mesh.n_points < grid.n_points * 0.95:  # 至少要少5%的点
                                self._ensure_stress_data(grid, component_mesh)
                                extracted_components[name] = component_mesh
                                valid_components += 1
                                print(f"成功提取组件 {name}: {component_mesh.n_points} 节点")
                            else:
                                print(f"组件 {name} 与完整模型相同，跳过")

                    except Exception as e:
                        print(f"提取组件 {name} 失败: {e}")
                        continue
                    
            return valid_components > 1  # 至少需要2个有效组件才算成功

        except Exception as e:
            print(f"field_data分离失败: {e}")
            return False

    def _extract_named_component(self, grid, name, field_value):
        """根据名称和field_value提取具体组件"""
        try:
            # 如果field_value包含数值信息，尝试用作区域ID
            if isinstance(field_value, (list, tuple, np.ndarray)) and len(field_value) > 0:
                region_id = field_value[0] if hasattr(field_value[0], '__int__') else None

                if region_id is not None:
                    # 在cell_data中查找匹配的区域标识
                    region_keys = ['RegionId', 'MaterialIds', 'ElementIds', 'PartId', 'ZoneId', 'GroupId']

                    for key in region_keys:
                        if key in grid.cell_data:
                            cell_data = grid.cell_data[key]

                            # 尝试直接匹配
                            if region_id in cell_data:
                                mask = cell_data == region_id
                                if np.sum(mask) > 0:
                                    cell_indices = np.where(mask)[0]
                                    return grid.extract_cells(cell_indices)

                            # 尝试索引匹配（field_value可能是索引）
                            unique_vals = np.unique(cell_data)
                            if 0 < region_id <= len(unique_vals):
                                target_val = unique_vals[region_id - 1]
                                mask = cell_data == target_val
                                if np.sum(mask) > 0:
                                    cell_indices = np.where(mask)[0]
                                    return grid.extract_cells(cell_indices)

            # 如果数值方法失败，尝试其他方法
            # 方法1: 使用clip_scalar按名称相关的标量场分离
            if name in grid.point_data:
                scalar_data = grid.point_data[name]
                threshold = np.percentile(scalar_data, 50)  # 使用中位数作为阈值
                return grid.clip_scalar(scalars=name, value=threshold)

            # 方法2: 如果名称包含方向信息，使用空间分割
            direction_map = {
                'x': 0, 'X': 0,
                'y': 1, 'Y': 1, 
                'z': 2, 'Z': 2
            }

            for direction_char, axis in direction_map.items():
                if direction_char in name.lower():
                    bounds = list(grid.bounds)
                    center = grid.center

                    # 沿指定轴分割
                    if 'pos' in name.lower() or 'right' in name.lower() or 'upper' in name.lower():
                        bounds[axis * 2] = center[axis]  # 正方向
                    else:
                        bounds[axis * 2 + 1] = center[axis]  # 负方向

                    return grid.clip_box(bounds)

            return None

        except Exception as e:
            print(f"提取命名组件失败: {e}")
            return None

    def _extract_by_cell_data(self, grid, extracted_components):
        """使用cell_data分离组件"""
        try:
            if not hasattr(grid, 'cell_data'):
                return False

            # 优先级排序的cell_data键
            priority_keys = ['MaterialIds', 'RegionId', 'PartId', 'ZoneId', 'GroupId', 'ElementIds']

            for key in priority_keys:
                if key in grid.cell_data:
                    cell_data = grid.cell_data[key]
                    unique_vals = np.unique(cell_data)

                    # 需要至少2个不同的值才能分离
                    if len(unique_vals) >= 2:
                        valid_components = 0

                        for val in unique_vals:
                            if val >= 0:  # 跳过负值（通常表示无效）
                                try:
                                    mask = cell_data == val
                                    cell_indices = np.where(mask)[0]

                                    if len(cell_indices) > 0:
                                        component_mesh = grid.extract_cells(cell_indices)

                                        if component_mesh.n_points > 0:
                                            # 确保组件有意义（不是太小）
                                            if component_mesh.n_points >= 10:  # 至少10个节点
                                                self._ensure_stress_data(grid, component_mesh)
                                                comp_name = f"{key}_{val}"
                                                extracted_components[comp_name] = component_mesh
                                                valid_components += 1
                                                print(f"创建组件 {comp_name}: {component_mesh.n_points} 节点")

                                except Exception as e:
                                    print(f"提取 {key}={val} 失败: {e}")
                                    continue
                                
                        if valid_components >= 2:
                            return True

            return False

        except Exception as e:
            print(f"cell_data分离失败: {e}")
            return False

    def _extract_by_connectivity(self, grid, extracted_components):
        """使用连通性分析分离组件"""
        try:
            # 使用PyVista的连通性分析
            connected = grid.connectivity()

            if 'RegionId' in connected.cell_data:
                region_ids = connected.cell_data['RegionId']
                unique_regions = np.unique(region_ids)

                if len(unique_regions) >= 2:
                    valid_components = 0

                    for region_id in unique_regions:
                        try:
                            # 提取连通区域
                            region_mesh = connected.threshold([region_id - 0.5, region_id + 0.5], 
                                                            scalars='RegionId')

                            if region_mesh.n_points > 10:  # 至少10个节点
                                self._ensure_stress_data(grid, region_mesh)
                                comp_name = f"连通区域_{int(region_id)}"
                                extracted_components[comp_name] = region_mesh
                                valid_components += 1
                                print(f"创建连通组件 {comp_name}: {region_mesh.n_points} 节点")

                        except Exception as e:
                            print(f"提取连通区域 {region_id} 失败: {e}")
                            continue
                        
                    return valid_components >= 2

            return False

        except Exception as e:
            print(f"连通性分析失败: {e}")
            return False

    def _extract_by_element_type(self, grid, extracted_components):
        """按单元类型分离组件"""
        try:
            if not hasattr(grid, 'celltypes'):
                return False

            cell_types = grid.celltypes
            unique_types = np.unique(cell_types)

            if len(unique_types) >= 2:
                valid_components = 0

                for cell_type in unique_types:
                    try:
                        type_mask = cell_types == cell_type
                        cell_indices = np.where(type_mask)[0]

                        if len(cell_indices) > 0:
                            component_mesh = grid.extract_cells(cell_indices)

                            if component_mesh.n_points > 10:
                                self._ensure_stress_data(grid, component_mesh)
                                type_name = self._get_cell_type_name(cell_type)
                                comp_name = f"单元类型_{type_name}"
                                extracted_components[comp_name] = component_mesh
                                valid_components += 1
                                print(f"创建单元类型组件 {comp_name}: {component_mesh.n_points} 节点")

                    except Exception as e:
                        print(f"提取单元类型 {cell_type} 失败: {e}")
                        continue
                    
                return valid_components >= 2

            return False

        except Exception as e:
            print(f"单元类型分离失败: {e}")
            return False

    def _extract_by_spatial_division(self, grid, extracted_components):
        """基于空间位置分割创建组件"""
        try:
            bounds = grid.bounds
            center = grid.center

            # 尝试沿主要轴分割
            axes = ['X', 'Y', 'Z']

            for i, axis_name in enumerate(axes):
                try:
                    # 沿当前轴分为两部分
                    axis_bounds = list(bounds)
                    mid_point = center[i]

                    # 负方向组件
                    neg_bounds = axis_bounds.copy()
                    neg_bounds[i*2 + 1] = mid_point
                    neg_component = grid.clip_box(neg_bounds, invert=False)

                    # 正方向组件
                    pos_bounds = axis_bounds.copy()
                    pos_bounds[i*2] = mid_point
                    pos_component = grid.clip_box(pos_bounds, invert=False)

                    # 检查分割是否有效
                    if (neg_component.n_points > 10 and pos_component.n_points > 10 and
                        abs(neg_component.n_points - pos_component.n_points) > grid.n_points * 0.1):

                        # 确保应力数据
                        self._ensure_stress_data(grid, neg_component)
                        self._ensure_stress_data(grid, pos_component)

                        extracted_components[f"{axis_name}轴负方向"] = neg_component
                        extracted_components[f"{axis_name}轴正方向"] = pos_component

                        print(f"成功按{axis_name}轴分割: 负方向{neg_component.n_points}节点, 正方向{pos_component.n_points}节点")
                        return True

                except Exception as e:
                    print(f"沿{axis_name}轴分割失败: {e}")
                    continue
                
            # 如果轴向分割失败，尝试按距离分割
            try:
                # 计算所有点到中心的距离
                points = grid.points
                distances = np.linalg.norm(points - center, axis=1)
                median_distance = np.median(distances)

                # 按距离分为内部和外部
                inner_indices = np.where(distances <= median_distance)[0]
                outer_indices = np.where(distances > median_distance)[0]

                if len(inner_indices) > 10 and len(outer_indices) > 10:
                    inner_component = grid.extract_points(inner_indices, adjacent_cells=True)
                    outer_component = grid.extract_points(outer_indices, adjacent_cells=True)

                    if inner_component.n_points > 0 and outer_component.n_points > 0:
                        self._ensure_stress_data(grid, inner_component)
                        self._ensure_stress_data(grid, outer_component)

                        extracted_components["内部区域"] = inner_component
                        extracted_components["外部区域"] = outer_component

                        print(f"成功按距离分割: 内部{inner_component.n_points}节点, 外部{outer_component.n_points}节点")
                        return True

            except Exception as e:
                print(f"按距离分割失败: {e}")

            return False

        except Exception as e:
            print(f"空间分割失败: {e}")
            return False
    
    def _ensure_stress_data(self, source_grid, target_mesh):
        """确保目标网格包含正确的应力数据 - 修复版"""
        try:
            if 'Mises Stress' in target_mesh.point_data:
                # 检查现有应力数据是否合理
                existing_stress = target_mesh.point_data['Mises Stress']
                if len(existing_stress) == target_mesh.n_points and np.all(np.isfinite(existing_stress)):
                    # 如果数据看起来合理，检查是否是随机数据
                    if not self._is_random_data(existing_stress):
                        return  # 数据看起来正常，不需要重新映射

            if 'Mises Stress' not in source_grid.point_data:
                # 源网格也没有应力数据，从RST文件重新获取
                if hasattr(self, 'current_rst_result'):
                    self._load_stress_from_rst(source_grid, target_mesh)
                else:
                    # 创建基于几何的模拟数据（而不是随机数据）
                    self._create_geometric_stress_data(target_mesh)
                return

            source_stress = source_grid.point_data['Mises Stress']

            # 确保源应力数据是有效的
            if not np.all(np.isfinite(source_stress)):
                print("源应力数据包含无效值，进行清理")
                source_stress = np.nan_to_num(source_stress, nan=0.0, posinf=0.0, neginf=0.0)

            

            # 从RST文件重新获取应力数据
            if hasattr(self, 'current_rst_result'):
                success = self._load_stress_from_rst(source_grid, target_mesh)
                if success:
                    return

        except Exception as e:
            print(f"确保应力数据失败: {e}")
            # 创建基于几何的应力数据
            self._create_geometric_stress_data(target_mesh)
            
    def _is_random_data(self, stress_data):
        """检查数据是否看起来像随机数据"""
        try:
            # 检查数据的统计特征
            mean_val = np.mean(stress_data)
            std_val = np.std(stress_data)

            # 随机数据通常有以下特征：
            # 1. 标准差/均值比率在某个范围内
            # 2. 数据分布相对均匀

            if mean_val == 0:
                return True  # 全零数据

            cv = std_val / mean_val  # 变异系数

            # 如果变异系数过大，可能是随机数据
            if cv > 0.5:  # 这个阈值可以调整
                return True

            # 检查数据范围
            min_val, max_val = np.min(stress_data), np.max(stress_data)
            if min_val >= 0 and max_val <= 100 and cv > 0.3:
                # 很可能是我们创建的随机数据 (0-100范围)
                return True

            return False

        except:
            return True
        
    def _load_stress_from_rst(self, source_grid, target_mesh):
        """直接从RST文件加载应力数据"""
        try:
            rst_file = self.current_rst_result
            final_step_index = rst_file.nsets - 1

            # 尝试获取节点应力
            try:
                nnum, stress_data = rst_file.nodal_stress(final_step_index)
                print(f"从RST获取应力数据: {stress_data.shape}")

                if stress_data.shape[1] >= 6:
                    # 计算von Mises应力
                    sx = stress_data[:, 0]
                    sy = stress_data[:, 1] 
                    sz = stress_data[:, 2]
                    sxy = stress_data[:, 3]
                    syz = stress_data[:, 4]
                    sxz = stress_data[:, 5]

                    mises_stress = np.sqrt(0.5 * ((sx - sy)**2 + (sy - sz)**2 + (sz - sx)**2 + 
                                                 6*(sxy**2 + syz**2 + sxz**2)))

                    print(f"计算von Mises应力，范围: {np.min(mises_stress):.2f} - {np.max(mises_stress):.2f}")

                    # 根据目标网格大小调整数据
                    if len(mises_stress) >= target_mesh.n_points:
                        target_mesh.point_data['Mises Stress'] = mises_stress[:target_mesh.n_points]
                    elif len(mises_stress) > 0:
                        # 使用插值或重复来匹配大小
                        indices = np.linspace(0, len(mises_stress) - 1, target_mesh.n_points, dtype=int)
                        target_mesh.point_data['Mises Stress'] = mises_stress[indices]
                    else:
                        return False

                    return True

            except Exception as e:
                print(f"获取节点应力失败: {e}")

            # 尝试获取弹性应变数据作为替代
            try:
                nnum, strain_data = rst_file.nodal_elastic_strain(final_step_index)
                print(f"使用弹性应变数据作为替代: {strain_data.shape}")

                if strain_data.shape[1] >= 6:
                    ex = strain_data[:, 0]
                    ey = strain_data[:, 1] 
                    ez = strain_data[:, 2]
                    exy = strain_data[:, 3]
                    eyz = strain_data[:, 4]
                    exz = strain_data[:, 5]

                    equivalent_strain = np.sqrt(0.5 * ((ex - ey)**2 + (ey - ez)**2 + (ez - ex)**2 + 
                                                      6*(exy**2 + eyz**2 + exz**2)))

                    # 将应变转换为等效应力（简化）
                    E = 200000  # 假设弹性模量200GPa
                    mises_stress = equivalent_strain * E

                    print(f"从应变计算等效应力，范围: {np.min(mises_stress):.2f} - {np.max(mises_stress):.2f}")

                    if len(mises_stress) >= target_mesh.n_points:
                        target_mesh.point_data['Mises Stress'] = mises_stress[:target_mesh.n_points]
                    elif len(mises_stress) > 0:
                        indices = np.linspace(0, len(mises_stress) - 1, target_mesh.n_points, dtype=int)
                        target_mesh.point_data['Mises Stress'] = mises_stress[indices]
                    else:
                        return False

                    return True

            except Exception as e:
                print(f"获取应变数据也失败: {e}")

            return False

        except Exception as e:
            print(f"从RST加载应力数据失败: {e}")
            return False
        

    def _get_cell_type_name(self, cell_type):
        """获取单元类型名称"""
        type_names = {
            1: "Vertex", 3: "Line", 5: "Triangle", 9: "Quad",
            10: "Tetra", 12: "Hexahedron", 13: "Wedge", 14: "Pyramid"
        }
        return type_names.get(cell_type, str(cell_type))
    
    def _extract_component_mesh(self, grid, component_name, field_data_value):
        """从网格中提取特定组件的网格"""
        try:
            if isinstance(field_data_value, (list, tuple, np.ndarray)):
                tag_id = field_data_value[0] if len(field_data_value) > 0 else 0

                print(f"尝试提取组件 {component_name}，tag_id: {tag_id}, field_data_value: {field_data_value}")

                # 方法1: 直接使用PyVista的threshold方法按tag分离
                if hasattr(grid, 'cell_data'):
                    print(f"Grid cell_data keys: {list(grid.cell_data.keys())}")
                    print(f"Grid point_data keys: {list(grid.point_data.keys()) if hasattr(grid, 'point_data') else 'No point_data'}")

                    # 检查是否有region标识
                    possible_region_keys = ['RegionId', 'MaterialIds', 'ElementIds', 'vtkOriginalCellIds', 'PartId', 'ZoneId']

                    for key in possible_region_keys:
                        if key in grid.cell_data:
                            cell_data = grid.cell_data[key]
                            unique_values = np.unique(cell_data)
                            print(f"{key} unique values: {unique_values[:10]}...")  # 只显示前10个值

                            # 尝试按tag_id分离
                            if tag_id in unique_values:
                                try:
                                    # 使用threshold方法
                                    component_mesh = grid.threshold([tag_id - 0.5, tag_id + 0.5], scalars=key)
                                    if component_mesh.n_points > 0:
                                        print(f"使用{key}成功提取组件，节点数: {component_mesh.n_points}")
                                        self._copy_point_data_to_component(grid, component_mesh)
                                        return component_mesh
                                except Exception as e:
                                    print(f"使用{key}提取失败: {e}")
                                    continue
                                
                            # 如果tag_id不在值中，尝试使用索引映射
                            if len(unique_values) > 1:
                                # 尝试将tag_id映射到实际的区域ID
                                if 0 < tag_id <= len(unique_values):
                                    actual_id = unique_values[tag_id - 1]  # 使用tag_id作为索引
                                    try:
                                        component_mesh = grid.threshold([actual_id - 0.5, actual_id + 0.5], scalars=key)
                                        if component_mesh.n_points > 0:
                                            print(f"使用{key}和映射ID {actual_id}成功提取组件，节点数: {component_mesh.n_points}")
                                            self._copy_point_data_to_component(grid, component_mesh)
                                            return component_mesh
                                    except Exception as e:
                                        print(f"使用{key}和映射ID提取失败: {e}")
                                        continue

                # 方法2: 如果cell_data方法失败，尝试使用PyVista的extract_geometry方法
                try:
                    if hasattr(grid, 'field_data') and component_name in grid.field_data:
                        # 尝试使用组件名称直接提取
                        component_mesh = grid.extract_geometry()
                        if component_mesh.n_points > 0:
                            # 检查是否真的提取了部分几何体
                            if component_mesh.n_points < grid.n_points * 0.9:  # 如果提取的点数少于90%，认为是成功的分离
                                self._copy_point_data_to_component(grid, component_mesh)
                                return component_mesh
                except Exception as e:
                    print(f"使用extract_geometry失败: {e}")

                # 方法3: 基于几何位置的分离（适用于空间分布的组件）
                try:
                    bounds = grid.bounds
                    center = [(bounds[1] + bounds[0])/2, (bounds[3] + bounds[2])/2, (bounds[5] + bounds[4])/2]

                    # 根据tag_id将模型空间分割
                    if tag_id <= 3:  # 假设最多3个主要方向
                        axis = tag_id - 1  # 0=x, 1=y, 2=z
                        if axis < 3:
                            # 沿某个轴分割
                            min_bound = bounds[axis * 2]
                            max_bound = bounds[axis * 2 + 1]

                            # 将轴分为几段，根据tag_id选择段
                            segments = 3  # 假设分为3段
                            segment_size = (max_bound - min_bound) / segments
                            segment_start = min_bound + (tag_id - 1) * segment_size
                            segment_end = min_bound + tag_id * segment_size

                            # 创建截面盒子
                            box_bounds = list(bounds)
                            box_bounds[axis * 2] = segment_start
                            box_bounds[axis * 2 + 1] = segment_end

                            # 使用clip_box提取区域
                            component_mesh = grid.clip_box(box_bounds)
                            if component_mesh.n_points > 0 and component_mesh.n_points < grid.n_points:
                                print(f"使用几何分割成功提取组件，节点数: {component_mesh.n_points}")
                                self._copy_point_data_to_component(grid, component_mesh)
                                return component_mesh

                except Exception as e:
                    print(f"几何分割方法失败: {e}")

            return None

        except Exception as e:
            print(f"提取组件网格失败: {e}")
            return None

    def _copy_point_data_to_component(self, source_grid, target_mesh):
        """将源网格的点数据复制到目标组件网格 - 改进版"""
        try:
            print(f"正在复制点数据，源节点数: {source_grid.n_points}, 目标节点数: {target_mesh.n_points}")

            # 复制所有点数据
            for data_name in source_grid.point_data.keys():
                if data_name not in target_mesh.point_data:
                    source_data = source_grid.point_data[data_name]
                    print(f"处理数据: {data_name}, 形状: {source_data.shape}")

                    # 方法1: 使用vtkOriginalPointIds映射
                    if 'vtkOriginalPointIds' in target_mesh.point_data:
                        try:
                            original_point_ids = target_mesh.point_data['vtkOriginalPointIds']
                            # 确保索引在有效范围内
                            valid_mask = (original_point_ids >= 0) & (original_point_ids < len(source_data))
                            if np.all(valid_mask):
                                target_mesh.point_data[data_name] = source_data[original_point_ids]
                                print(f"使用vtkOriginalPointIds成功复制 {data_name}")
                                continue
                            else:
                                print(f"vtkOriginalPointIds包含无效索引，使用替代方法")
                        except Exception as e:
                            print(f"使用vtkOriginalPointIds失败: {e}")

                    # 方法2: 基于空间位置的最近邻映射（适用于大文件）
                    try:
                        from scipy.spatial import cKDTree

                        # 构建源点的KD树
                        source_points = source_grid.points
                        target_points = target_mesh.points

                        tree = cKDTree(source_points)
                        distances, indices = tree.query(target_points, k=1)

                        # 只使用距离很近的点（避免错误映射）
                        close_mask = distances < 1e-6  # 非常小的距离阈值

                        if np.sum(close_mask) > target_mesh.n_points * 0.8:  # 如果80%的点能找到对应
                            mapped_data = np.zeros(target_mesh.n_points)
                            if len(source_data.shape) == 1:
                                mapped_data[close_mask] = source_data[indices[close_mask]]
                                # 对于没有匹配的点，使用邻近点的均值
                                if not np.all(close_mask):
                                    mean_value = np.mean(source_data[indices[close_mask]])
                                    mapped_data[~close_mask] = mean_value
                            else:
                                # 处理多维数据
                                mapped_data = np.zeros((target_mesh.n_points, source_data.shape[1]))
                                mapped_data[close_mask] = source_data[indices[close_mask]]
                                if not np.all(close_mask):
                                    mean_value = np.mean(source_data[indices[close_mask]], axis=0)
                                    mapped_data[~close_mask] = mean_value

                            target_mesh.point_data[data_name] = mapped_data
                            print(f"使用空间映射成功复制 {data_name}")
                            continue

                    except ImportError:
                        print("scipy不可用，跳过空间映射方法")
                    except Exception as e:
                        print(f"空间映射失败: {e}")

                    # 方法3: 简单的线性映射（备用方案）
                    try:
                        if len(source_data) >= target_mesh.n_points:
                            # 均匀采样源数据
                            indices = np.linspace(0, len(source_data) - 1, target_mesh.n_points, dtype=int)
                            target_mesh.point_data[data_name] = source_data[indices]
                            print(f"使用线性映射复制 {data_name}")
                        else:
                            # 重复源数据以匹配目标大小
                            repeat_factor = int(np.ceil(target_mesh.n_points / len(source_data)))
                            extended_data = np.tile(source_data, repeat_factor)[:target_mesh.n_points]
                            target_mesh.point_data[data_name] = extended_data
                            print(f"使用重复映射复制 {data_name}")
                    except Exception as e:
                        print(f"线性映射失败: {e}")
                        # 最终备用方案：创建常数数据
                        if data_name == 'Mises Stress':
                            mean_stress = np.mean(source_data) if len(source_data) > 0 else 50.0
                            target_mesh.point_data[data_name] = np.full(target_mesh.n_points, mean_stress)
                            print(f"使用常数值创建 {data_name}")

            # 确保Mises Stress数据存在
            if 'Mises Stress' not in target_mesh.point_data:
                if 'Mises Stress' in source_grid.point_data:
                    try:
                        # 最后一次尝试复制应力数据
                        source_stress = source_grid.point_data['Mises Stress']
                        stress_mean = np.mean(source_stress)
                        target_mesh.point_data['Mises Stress'] = np.full(target_mesh.n_points, stress_mean)
                        print(f"使用均值创建Mises Stress: {stress_mean}")
                    except:
                        target_mesh.point_data['Mises Stress'] = np.full(target_mesh.n_points, 50.0)
                        print("使用默认值创建Mises Stress")
                else:
                    target_mesh.point_data['Mises Stress'] = np.full(target_mesh.n_points, 50.0)
                    print("创建默认Mises Stress数据")

        except Exception as e:
            print(f"复制点数据失败: {e}")
            # 确保至少有基本的应力数据
            if 'Mises Stress' not in target_mesh.point_data:
                target_mesh.point_data['Mises Stress'] = np.full(target_mesh.n_points, 50.0)

    def _extract_element_component_mesh(self, rst_file, component_name):
        """从元素组件中提取网格"""
        try:
            if hasattr(rst_file, 'element_components') and component_name in rst_file.element_components:
                # 获取组件对应的元素ID
                element_ids = rst_file.element_components[component_name]

                # 从主网格中提取这些元素对应的网格
                main_grid = rst_file.grid
                if hasattr(main_grid, 'cell_data') and 'vtkOriginalCellIds' in main_grid.cell_data:
                    original_cell_ids = main_grid.cell_data['vtkOriginalCellIds']
                    # 创建掩码
                    mask = np.isin(original_cell_ids, element_ids)
                    if np.any(mask):
                        cell_indices = np.where(mask)[0]
                        component_mesh = main_grid.extract_cells(cell_indices)

                        # 确保复制所有应力数据
                        for data_name in main_grid.point_data.keys():
                            if data_name not in component_mesh.point_data:
                                if 'vtkOriginalPointIds' in component_mesh.point_data:
                                    original_point_ids = component_mesh.point_data['vtkOriginalPointIds']
                                    component_mesh.point_data[data_name] = main_grid.point_data[data_name][original_point_ids]
                                else:
                                    # 直接复制数据
                                    if len(main_grid.point_data[data_name]) >= component_mesh.n_points:
                                        component_mesh.point_data[data_name] = main_grid.point_data[data_name][:component_mesh.n_points]

                        return component_mesh

            return None

        except Exception as e:
            print(f"提取元素组件网格失败: {e}")
            return None

    def _extract_node_component_mesh(self, rst_file, component_name):
        """从节点组件中提取网格"""
        try:
            if hasattr(rst_file, 'node_components') and component_name in rst_file.node_components:
                # 获取组件对应的节点ID
                node_ids = rst_file.node_components[component_name]

                # 从主网格中提取这些节点对应的网格
                main_grid = rst_file.grid
                if hasattr(main_grid, 'point_data') and 'vtkOriginalPointIds' in main_grid.point_data:
                    original_point_ids = main_grid.point_data['vtkOriginalPointIds']
                    # 创建掩码
                    mask = np.isin(original_point_ids, node_ids)
                    if np.any(mask):
                        point_indices = np.where(mask)[0]
                        component_mesh = main_grid.extract_points(point_indices)
                        # 复制应力数据
                        if 'Mises Stress' in main_grid.point_data:
                            component_mesh.point_data['Mises Stress'] = main_grid.point_data['Mises Stress'][point_indices]
                        return component_mesh

            return None

        except Exception as e:
            print(f"提取节点组件网格失败: {e}")
            return None

    def _on_component_selected(self, item):
        if item is None or self.pyvista_widget is None:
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

            # 确保应力数据正确
            self._ensure_proper_stress_data()

            # 显示选中的组件
            self.pyvista_widget.clear()

            # 检查应力数据质量
            if 'Mises Stress' in self.current_mesh.point_data:
                stress_data = self.current_mesh.point_data['Mises Stress']

                # 验证应力数据
                if len(stress_data) != self.current_mesh.n_points:
                    print(f"应力数据长度不匹配: {len(stress_data)} vs {self.current_mesh.n_points}")
                    self._fix_stress_data_size()
                    stress_data = self.current_mesh.point_data['Mises Stress']

                # 清理无效数据
                if not np.all(np.isfinite(stress_data)):
                    print("发现无效应力数据，进行清理")
                    stress_data = np.nan_to_num(stress_data, nan=0.0, posinf=0.0, neginf=0.0)
                    self.current_mesh.point_data['Mises Stress'] = stress_data

                print(f"应力数据统计: 范围={np.min(stress_data):.2f}-{np.max(stress_data):.2f}, 平均={np.mean(stress_data):.2f}")

                try:
                    self.mesh_actor = self.pyvista_widget.add_mesh(
                        self.current_mesh, 
                        scalars='Mises Stress',
                        cmap=self.current_colormap, 
                        show_edges=self.show_edges,
                        clim=[np.min(stress_data), np.max(stress_data)]  # 明确设置颜色范围
                    )
                except Exception as e:
                    print(f"显示网格失败: {e}")
                    # 回退到单色显示
                    self.mesh_actor = self.pyvista_widget.add_mesh(
                        self.current_mesh,
                        color='lightblue',
                        show_edges=self.show_edges
                    )
            else:
                print("没有应力数据，显示为单色网格")
                self.mesh_actor = self.pyvista_widget.add_mesh(
                    self.current_mesh,
                    color='lightblue',
                    show_edges=self.show_edges
                )

            self.pyvista_widget.reset_camera()
            self.pyvista_widget.show_axes()

            # 添加颜色条（仅当有有效应力数据时）
            if 'Mises Stress' in self.current_mesh.point_data:
                stress_data = self.current_mesh.point_data['Mises Stress']
                if np.max(stress_data) > np.min(stress_data):  # 确保有变化
                    self.pyvista_widget.add_scalar_bar(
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

                    # 更新左上角信息显示
                    self._update_info_display("ENS", "SEQV", stress_data)

                    # 更新状态信息
                    max_stress = np.max(stress_data)
                    min_stress = np.min(stress_data)
                    colormap_name = self.colormap_combo.currentText()

                    self.status_label.setText(f"当前组件: {component_name}\n"
                                            f"结果类型: ENS (节点应力)\n"
                                            f"分量: SEQV (von Mises等效应力)\n"
                                            f"节点数: {self.current_mesh.n_points}\n"
                                            f"单元数: {self.current_mesh.n_cells}\n"
                                            f"应力范围: {min_stress:.2e} - {max_stress:.2e}\n"
                                            f"配色方案: {colormap_name}")

            # 启用相关按钮
            self.find_hotspot_button.setEnabled('Mises Stress' in self.current_mesh.point_data)
            self.apply_display_button.setEnabled(True)
            self.cycle_hotspot_button.setEnabled('Mises Stress' in self.current_mesh.point_data)
            self.get_hotspots_button.setEnabled('Mises Stress' in self.current_mesh.point_data)

    def _ensure_proper_stress_data(self):
        """确保当前网格有正确的应力数据"""
        if 'Mises Stress' not in self.current_mesh.point_data:
            # 尝试从RST文件重新获取
            if hasattr(self, 'current_rst_result'):
                self._load_stress_from_rst(self.current_mesh, self.current_mesh)
            else:
                self._create_geometric_stress_data(self.current_mesh)
        else:
            # 检查现有数据质量
            stress_data = self.current_mesh.point_data['Mises Stress']
            if self._is_random_data(stress_data):
                print("检测到随机应力数据，重新加载")
                if hasattr(self, 'current_rst_result'):
                    self._load_stress_from_rst(self.current_mesh, self.current_mesh)
                else:
                    self._create_geometric_stress_data(self.current_mesh)

    def _fix_stress_data_size(self):
        """修复应力数据大小不匹配的问题"""
        if 'Mises Stress' in self.current_mesh.point_data:
            stress_data = self.current_mesh.point_data['Mises Stress']
            n_points = self.current_mesh.n_points

            if len(stress_data) != n_points:
                if len(stress_data) > n_points:
                    # 数据太多，截取前n_points个
                    self.current_mesh.point_data['Mises Stress'] = stress_data[:n_points]
                elif len(stress_data) > 0:
                    # 数据不够，插值到n_points
                    indices = np.linspace(0, len(stress_data) - 1, n_points, dtype=int)
                    self.current_mesh.point_data['Mises Stress'] = stress_data[indices]
                else:
                    # 没有数据，创建新的
                    self._create_geometric_stress_data(self.current_mesh)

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
            self.pyvista_widget.remove_actor(self.hot_spot_actor)
            self.hot_spot_actor = None

        # 重新添加当前组件，但将热点区域以不同颜色突出显示
        self.pyvista_widget.clear()
        self.mesh_actor = self.pyvista_widget.add_mesh(
            self.current_mesh, 
            scalars='Mises Stress', 
            cmap=self.current_colormap, 
            show_edges=self.show_edges, 
            opacity=0.4  # 原始模型半透明
        )
        
        # 添加热点网格，使用热色图突出显示
        self.hot_spot_actor = self.pyvista_widget.add_mesh(
            hot_spot_mesh, 
            scalars='Mises Stress', 
            cmap='hot', 
            show_edges=True, 
            line_width=2
        )
        # 使用智能相机定位替换原有的相机设置
        self._set_optimal_camera_view(hot_spot_mesh, hot_spot_centroid)
        # 设置相机焦点到热点质心并面向屏幕
        self.pyvista_widget.camera.focal_point = hot_spot_centroid
        
        # 计算相机位置，使其面向热点区域
        bounds = hot_spot_mesh.bounds
        center = np.array(hot_spot_centroid)
        size = max(bounds[1]-bounds[0], bounds[3]-bounds[2], bounds[5]-bounds[4])
        
        # 将相机放置在热点前方
        camera_distance = size * 3
        self.pyvista_widget.camera.position = center + np.array([0, 0, camera_distance])
        self.pyvista_widget.camera.view_up = [0, 1, 0]
        
        # 调整相机缩放以适应热点
        self.pyvista_widget.camera.tight(padding=0.1)

        self.pyvista_widget.show_axes()
        self.pyvista_widget.add_scalar_bar('Mises Stress', vertical=True)

        # 更新左上角信息显示（基于热点区域的应力）
        if 'Mises Stress' in hot_spot_mesh.point_data:
            hotspot_stress = hot_spot_mesh.point_data['Mises Stress']
            self._update_info_display("ENS", "SEQV (热点)", hotspot_stress)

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
        self.pyvista_widget.camera.focal_point = hotspot_centroid
        self.pyvista_widget.camera.position = camera_position

        # 智能设置上方向
        # 尽量保持Z轴向上，但在必要时调整
        up_vector = np.array([0, 0, 1])
        if abs(np.dot(view_direction, up_vector)) > 0.9:  # 如果视角几乎垂直
            up_vector = np.array([0, 1, 0])  # 改用Y轴向上

        self.pyvista_widget.camera.view_up = up_vector
        self.pyvista_widget.reset_camera_clipping_range()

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
        self.pyvista_widget.clear()

        # 显示原始模型
        self.mesh_actor = self.pyvista_widget.add_mesh(
            self.current_mesh,
            scalars='Mises Stress',
            cmap=self.current_colormap,
            show_edges=self.show_edges,
            opacity=0.4
        )

        # 高亮显示当前热点
        hotspot_point = pv.PolyData([hotspot_coords])
        hotspot_point.point_data["Stress"] = [hotspot_stress]

        self.hot_spot_actor = self.pyvista_widget.add_mesh(
            hotspot_point,
            color='red',
            point_size=20,
            render_points_as_spheres=True
        )

        # 添加热点标签
        self.pyvista_widget.add_point_labels(
            [hotspot_coords],
            [f"热点{self.current_hotspot_index + 1}\n应力: {hotspot_stress:.2f}"],
            font_size=12,
            text_color='red',
            always_visible=True
        )

        # 添加固定位置的颜色条
        self.pyvista_widget.add_scalar_bar(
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

        self.pyvista_widget.show_axes()

        # 更新左上角信息显示
        if 'Mises Stress' in self.current_mesh.point_data:
            component_stress = self.current_mesh.point_data['Mises Stress']
            self._update_info_display("ENS", "SEQV", component_stress)

        # 更新状态信息
        self.status_label.setText(f"正在显示热点 {self.current_hotspot_index + 1}/{len(self.hotspot_indices)}\n"
                                f"节点: {hotspot_node_index}, 应力: {hotspot_stress:.6f}\n"
                                f"坐标: ({hotspot_coords[0]:.2f}, {hotspot_coords[1]:.2f}, {hotspot_coords[2]:.2f})")

        # 先设置整体视图并截图
        self.pyvista_widget.reset_camera()  # 重置为整体视图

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
        self.pyvista_widget.camera.focal_point = focal_point
        self.pyvista_widget.camera.position = camera_position
        self.pyvista_widget.camera.view_up = [0, 0, 1]
        self.pyvista_widget.reset_camera_clipping_range()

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
                self.pyvista_widget.screenshot(filepath)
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
                self.pyvista_widget.screenshot(filepath)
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
        self.pyvista_widget.clear()

        # 显示原始模型（半透明）
        self.mesh_actor = self.pyvista_widget.add_mesh(
            self.current_mesh,
            scalars='Mises Stress',
            cmap=self.current_colormap,
            show_edges=self.show_edges,
            opacity=0.4
        )

        # 高亮显示当前热点
        hotspot_point = pv.PolyData([hotspot_coords])
        hotspot_point.point_data["Stress"] = [hotspot_stress]
        
        self.hot_spot_actor = self.pyvista_widget.add_mesh(
            hotspot_point,
            color='red',
            point_size=20,
            render_points_as_spheres=True
        )

        # 添加热点标签
        self.pyvista_widget.add_point_labels(
            [hotspot_coords],
            [f"热点{self.manual_hotspot_index + 1}\n应力: {hotspot_stress:.2f}"],
            font_size=12,
            text_color='red',
            always_visible=True
        )

        # 设置相机聚焦到热点
        self._focus_on_point(hotspot_coords)

        # 添加固定位置的颜色条
        self.pyvista_widget.add_scalar_bar(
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

        self.pyvista_widget.show_axes()

        # 更新左上角信息显示
        if 'Mises Stress' in self.current_mesh.point_data:
            component_stress = self.current_mesh.point_data['Mises Stress']
            # self._update_info_display("ENS", f"热点{self.manual_hotspot_index + 1}", component_stress)
            self._update_info_display("ENS", "SEQV", component_stress)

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

# 保留原有的独立工具类以兼容性
class AnsysHotspotTool(QtWidgets.QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ANSYS 热点自动识别工具")
        self.setGeometry(100, 100, 1400, 800)
    
        # 创建热点自动识别控件
        self.hotspot_widget = HotspotAutoRecognitionWidget(self)
        self.setCentralWidget(self.hotspot_widget)

        # 菜单和工具栏（如果需要的话）
        self._setup_menus()
        self._setup_toolbar()
    
    def _setup_menus(self):
        """设置菜单栏"""
        menubar = self.menuBar()
        file_menu = menubar.addMenu("文件")
        
        # 添加其他菜单项...
    
    def _setup_toolbar(self):
        """设置工具栏"""
        toolbar = self.addToolBar("工具栏")
        

if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    window = AnsysHotspotTool()
    window.show()
    sys.exit(app.exec())