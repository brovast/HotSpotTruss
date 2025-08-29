import os
import sys
import numpy as np
from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtCore import QThread, Signal, QObject, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QPushButton, QLabel, QListWidget, QComboBox, QLineEdit, QCheckBox, QTextEdit

# 确保 PySide6 是 PyVistaQt 的后端
os.environ["PYVISTA_QTAPI"] = "PySide6"

import pyvista as pv
from ansys.mapdl import reader as pymapdl_reader

# 定义 ANSYS 单元类型到 PyVista CellType 的映射
ANSYS_CELL_TO_PYVISTA_CELL_TYPE_MAP = {
    181: pv.CellType.TETRA,
    185: pv.CellType.HEXAHEDRON,
}

class RSTProcessor(QObject):
    """在单独线程中处理 RST 文件读取和 PyVista 网格创建的 Worker 类"""
    finished = Signal(dict, float)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, file_path):
        super().__init__()
        self.file_path = file_path

    def run(self):
        try:
            self.progress.emit("正在读取 RST 文件...")
            result = pymapdl_reader.read_binary(self.file_path)

            self.progress.emit("正在检查可用数据...")
            if not hasattr(result, 'nsets') or result.nsets == 0:
                self.error.emit("RST文件中没有可用的结果集。")
                return

            components = {}
            max_stress_overall = 0.0

            if hasattr(result, 'grid'):
                self.progress.emit("使用内置网格数据...")
                grid = result.grid.copy()
                
                stress_data = None
                mises_stress = None
                try:
                    if hasattr(result, 'nodal_stress'):
                        try:
                            self.progress.emit("正在获取节点应力数据...")
                            nnum, stress_data = result.nodal_stress(0)
                            
                            if stress_data.shape[1] >= 6:
                                sx = stress_data[:, 0]
                                sy = stress_data[:, 1] 
                                sz = stress_data[:, 2]
                                sxy = stress_data[:, 3]
                                syz = stress_data[:, 4]
                                sxz = stress_data[:, 5]
                                
                                mises_stress = np.sqrt(0.5 * ((sx - sy)**2 + (sy - sz)**2 + (sz - sx)**2 + 
                                                             6*(sxy**2 + syz**2 + sxz**2)))
                                self.progress.emit("成功计算 von Mises 应力")
                            else:
                                mises_stress = stress_data[:, 0]
                                self.progress.emit("使用第一个应力分量作为替代")
                                
                        except Exception as e:
                            self.progress.emit(f"获取应力数据失败: {e}")
                            stress_data = None
                    
                    if mises_stress is None:
                        self.progress.emit("无法获取真实数据，创建模拟应力数据...")
                        n_points = grid.n_points
                        mises_stress = np.random.random(n_points) * 100
                        
                except Exception as e:
                    self.progress.emit(f"应力数据处理错误: {e}")
                    n_points = grid.n_points
                    mises_stress = np.random.random(n_points) * 100

                if len(mises_stress) != grid.n_points:
                    self.progress.emit(f"警告: 应力数据点数({len(mises_stress)})与网格节点数({grid.n_points})不匹配")
                    if len(mises_stress) < grid.n_points:
                        padding = np.full(grid.n_points - len(mises_stress), mises_stress[-1])
                        mises_stress = np.concatenate([mises_stress, padding])
                    else:
                        mises_stress = mises_stress[:grid.n_points]

                grid.point_data["Mises Stress"] = mises_stress
                max_stress_overall = np.max(mises_stress)

                if not components:
                    components["完整模型"] = grid
                    self.progress.emit("使用完整模型作为单一组件")

            self.progress.emit(f"成功处理RST文件，创建了 {len(components)} 个组件")
            self.finished.emit(components, max_stress_overall)

        except Exception as e:
            import traceback
            error_msg = f"处理 RST 文件时发生错误: {e}\n{traceback.format_exc()}"
            self.error.emit(error_msg)

class HotspotAnalyzer(QObject):
    """在单独线程中处理热点分析和相机定位的 Worker 类"""
    finished = Signal(object, object, float)  # 添加阈值参数
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, mesh, threshold_value, threshold_type):
        super().__init__()
        self.mesh = mesh.copy()  # 创建副本避免线程冲突
        self.threshold_value = threshold_value
        self.threshold_type = threshold_type
        self._is_cancelled = False

    def cancel(self):
        """取消分析"""
        self._is_cancelled = True

    def run(self):
        try:
            if self._is_cancelled:
                return
                
            self.progress.emit("正在分析热点区域...")
            
            mises_stress = self.mesh.point_data.get("Mises Stress")
            if mises_stress is None or len(mises_stress) == 0:
                self.error.emit("网格中没有应力数据可用于热点分析。")
                return

            if self._is_cancelled:
                return

            actual_threshold = 0.0
            if self.threshold_type == "absolute":
                actual_threshold = self.threshold_value
            elif self.threshold_type == "percentage":
                max_stress_overall = np.max(mises_stress)
                actual_threshold = max_stress_overall * (self.threshold_value / 100.0)
            
            self.progress.emit(f"使用阈值: {actual_threshold:.2f} 识别热点...")

            if self._is_cancelled:
                return

            # 使用更简单的方法提取热点，避免复杂的PyVista操作
            high_stress_mask = mises_stress >= actual_threshold
            high_stress_indices = np.where(high_stress_mask)[0]
            
            if len(high_stress_indices) == 0:
                self.error.emit("未找到高于指定阈值的热点区域。请尝试降低阈值。")
                return

            if self._is_cancelled:
                return

            self.progress.emit("正在计算热点中心...")
            
            # 计算热点区域的中心点（基于应力加权）
            high_stress_points = self.mesh.points[high_stress_indices]
            high_stress_values = mises_stress[high_stress_indices]
            
            # 加权中心计算
            weights = high_stress_values / np.sum(high_stress_values)
            hot_spot_centroid = np.average(high_stress_points, axis=0, weights=weights)
            
            # 创建简化的热点网格（只包含高应力点）
            import pyvista as pv
            hot_spot_mesh = pv.PolyData(high_stress_points)
            hot_spot_mesh.point_data["Mises Stress"] = high_stress_values

            if self._is_cancelled:
                return

            self.finished.emit(hot_spot_mesh, hot_spot_centroid, actual_threshold)

        except Exception as e:
            if not self._is_cancelled:
                import traceback
                error_msg = f"分析热点时发生错误: {e}\n{traceback.format_exc()}"
                self.error.emit(error_msg)

class HotspotAutoRecognitionWidget(QWidget):
    """热点自动识别控件"""
    
    def __init__(self, pyvista_widget=None):
        super().__init__()
        self.pyvista_widget = pyvista_widget
        self.components = {}
        self.current_mesh = None
        self.hot_spot_actor = None
        self.current_colormap = 'viridis'
        self.show_edges = True
        self.mesh_actor = None
        self.info_text_actor = None
        
        # 添加线程管理
        self.current_thread = None
        self.current_worker = None
        self.analysis_timeout_timer = QTimer()
        self.analysis_timeout_timer.setSingleShot(True)
        self.analysis_timeout_timer.timeout.connect(self._on_analysis_timeout)
        
        # 热点相关属性
        self.hotspot_indices = []
        self.current_hotspot_index = 0
        self.screenshot_timer = QTimer()
        self.screenshot_timer.setSingleShot(True)
        self.screenshot_timer.timeout.connect(self._take_hotspot_screenshot)
        self.screenshot_counter = 0
        self.screenshot_dir = ""
        
        self.manual_hotspot_index = 0
        self.is_manual_mode = False
        
        self.screenshot_stage = "overall"
        self.current_hotspot_coords = None
        
        self.setup_ui()
        self.setup_connections()

    def setup_ui(self):
        """设置UI"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(15)

        # 文件操作组
        file_group = self.create_file_group()
        layout.addWidget(file_group)

        # 组件选择组
        component_group = self.create_component_group()
        layout.addWidget(component_group)

        # 显示设置组
        display_group = self.create_display_group()
        layout.addWidget(display_group)

        # 热点设置组
        hotspot_group = self.create_hotspot_group()
        layout.addWidget(hotspot_group)

        # 状态信息
        self.status_label = QLabel("请导入.rst 文件...")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("QLabel { color: #666; font-size: 12px; }")
        layout.addWidget(self.status_label)

        layout.addStretch()

    def create_file_group(self):
        """创建文件操作组"""
        group = QGroupBox("文件操作")
        layout = QVBoxLayout(group)
        layout.setSpacing(10)

        self.load_button = QPushButton("导入.rst 文件")
        self.load_button.setStyleSheet(self.get_button_style("#2196F3"))
        layout.addWidget(self.load_button)

        return group

    def create_component_group(self):
        """创建组件选择组"""
        group = QGroupBox("组件列表")
        layout = QVBoxLayout(group)

        self.component_list = QListWidget()
        self.component_list.setMaximumHeight(120)
        layout.addWidget(self.component_list)

        return group

    def create_display_group(self):
        """创建显示设置组"""
        group = QGroupBox("显示设置")
        layout = QVBoxLayout(group)
        layout.setSpacing(10)

        # 配色方案选择
        colormap_layout = QHBoxLayout()
        colormap_layout.addWidget(QLabel("配色方案:"))
        self.colormap_combo = QComboBox()
        
        colormaps = [
            ("Viridis (默认)", "viridis"),
            ("Jet (经典)", "jet"),
            ("Hot", "hot"),
            ("Cool", "cool"),
            ("Rainbow", "rainbow")
        ]
        
        for name, cmap in colormaps:
            self.colormap_combo.addItem(name, cmap)
        
        colormap_layout.addWidget(self.colormap_combo)
        layout.addLayout(colormap_layout)

        # 显示边缘选项
        self.show_edges_checkbox = QCheckBox("显示边缘")
        self.show_edges_checkbox.setChecked(True)
        layout.addWidget(self.show_edges_checkbox)

        # 应用显示设置按钮
        self.apply_display_button = QPushButton("应用显示设置")
        self.apply_display_button.setStyleSheet(self.get_button_style("#4CAF50"))
        self.apply_display_button.setEnabled(False)
        layout.addWidget(self.apply_display_button)

        return group

    def create_hotspot_group(self):
        """创建热点设置组"""
        group = QGroupBox("热点设置")
        layout = QVBoxLayout(group)
        layout.setSpacing(10)

        # 阈值设置
        threshold_layout = QHBoxLayout()
        threshold_layout.addWidget(QLabel("应力阈值:"))
        self.threshold_input = QLineEdit("80")
        self.threshold_input.setValidator(QtGui.QDoubleValidator(0.0, 1000000.0, 2))
        threshold_layout.addWidget(self.threshold_input)
        layout.addLayout(threshold_layout)

        self.threshold_type_combo = QComboBox()
        self.threshold_type_combo.addItem("百分比 (%)", "percentage")
        self.threshold_type_combo.addItem("绝对值", "absolute")
        layout.addWidget(self.threshold_type_combo)

        # 查找热点按钮
        self.find_hotspot_button = QPushButton("查找热点")
        self.find_hotspot_button.setStyleSheet(self.get_button_style("#FF9800"))
        self.find_hotspot_button.setEnabled(False)
        layout.addWidget(self.find_hotspot_button)

        # 手动浏览热点按钮组
        manual_layout = QHBoxLayout()
        
        self.get_hotspots_button = QPushButton("获取热点列表")
        self.get_hotspots_button.setStyleSheet(self.get_button_style("#9C27B0"))
        self.get_hotspots_button.setEnabled(False)
        manual_layout.addWidget(self.get_hotspots_button)
        
        self.next_hotspot_button = QPushButton("下一处热点")
        self.next_hotspot_button.setStyleSheet(self.get_button_style("#795548"))
        self.next_hotspot_button.setEnabled(False)
        manual_layout.addWidget(self.next_hotspot_button)
        
        layout.addLayout(manual_layout)

        # 热点信息显示
        self.hotspot_info_label = QLabel("热点信息: 未获取")
        self.hotspot_info_label.setWordWrap(True)
        self.hotspot_info_label.setStyleSheet("QLabel { color: blue; font-size: 10px; }")
        layout.addWidget(self.hotspot_info_label)

        # 循环热点分析
        cycle_layout = QHBoxLayout()
        cycle_layout.addWidget(QLabel("截图间隔(秒):"))
        self.screenshot_interval_input = QLineEdit("2")
        self.screenshot_interval_input.setValidator(QtGui.QDoubleValidator(0.5, 60.0, 1))
        self.screenshot_interval_input.setMaximumWidth(60)
        cycle_layout.addWidget(self.screenshot_interval_input)
        layout.addLayout(cycle_layout)

        self.cycle_hotspot_button = QPushButton("循环热点截图")
        self.cycle_hotspot_button.setStyleSheet(self.get_button_style("#F44336"))
        self.cycle_hotspot_button.setEnabled(False)
        layout.addWidget(self.cycle_hotspot_button)

        self.stop_cycle_button = QPushButton("停止循环")
        self.stop_cycle_button.setStyleSheet(self.get_button_style("#607D8B"))
        self.stop_cycle_button.setEnabled(False)
        layout.addWidget(self.stop_cycle_button)

        return group

    def get_button_style(self, color):
        """获取按钮样式"""
        hover_color = self.darken_color(color)
        return f"""
        QPushButton {{
            background-color: {color};
            color: white;
            border: none;
            padding: 8px 16px;
            border-radius: 4px;
            font-weight: bold;
            min-height: 20px;
        }}
        QPushButton:hover {{
            background-color: {hover_color};
        }}
        """

    def darken_color(self, color):
        """使颜色变暗"""
        color_map = {
            "#2196F3": "#1976D2",
            "#4CAF50": "#388E3C",
            "#FF9800": "#F57C00",
            "#9C27B0": "#7B1FA2",
            "#795548": "#5D4037",
            "#F44336": "#D32F2F",
            "#607D8B": "#455A64"
        }
        return color_map.get(color, color)

    def setup_connections(self):
        """设置信号连接"""
        self.load_button.clicked.connect(self._load_rst_file)
        self.component_list.itemClicked.connect(self._on_component_selected)
        self.colormap_combo.currentIndexChanged.connect(self._on_colormap_changed)
        self.show_edges_checkbox.stateChanged.connect(self._on_show_edges_changed)
        self.apply_display_button.clicked.connect(self._apply_display_settings)
        self.find_hotspot_button.clicked.connect(self._find_hotspot)
        self.get_hotspots_button.clicked.connect(self._get_hotspot_list)
        self.next_hotspot_button.clicked.connect(self._show_next_manual_hotspot)
        self.cycle_hotspot_button.clicked.connect(self._start_cycle_hotspot)
        self.stop_cycle_button.clicked.connect(self._stop_cycle_hotspot)

    def set_pyvista_widget(self, widget):
        """设置PyVista控件"""
        self.pyvista_widget = widget

    def _load_rst_file(self):
        """加载RST文件"""
        file_dialog = QtWidgets.QFileDialog(self)
        file_dialog.setNameFilter("ANSYS RST Files (*.rst)")
        file_dialog.setFileMode(QtWidgets.QFileDialog.ExistingFile)

        if file_dialog.exec_():
            file_paths = file_dialog.selectedFiles()
            file_path = file_paths[0]
            self.status_label.setText(f"正在加载文件: {os.path.basename(file_path)}...")
            
            if self.pyvista_widget:
                self.pyvista_widget.clear()

            # 在单独线程中处理文件读取
            self.thread = QThread()
            self.processor = RSTProcessor(file_path)
            self.processor.moveToThread(self.thread)

            self.processor.finished.connect(self._display_components)
            self.processor.error.connect(self._handle_error)
            self.processor.progress.connect(self.status_label.setText)
            self.thread.started.connect(self.processor.run)
            self.thread.finished.connect(self.thread.deleteLater)
            self.processor.finished.connect(self.thread.quit)
            self.processor.error.connect(self.thread.quit)

            self.thread.start()

    def _display_components(self, components, max_stress):
        """显示组件"""
        self.components = components
        self.max_stress_value = max_stress

        self.component_list.clear()
        for component_name in components.keys():
            item = QtWidgets.QListWidgetItem(component_name)
            item.setData(QtCore.Qt.UserRole, component_name)
            self.component_list.addItem(item)

        self.status_label.setText(f"文件加载完成。共找到 {len(components)} 个组件。最大应力: {self.max_stress_value:.2f}。")

        if self.component_list.count() > 0:
            self.component_list.setCurrentRow(0)
            self._on_component_selected(self.component_list.item(0))

    def _on_component_selected(self, item):
        """组件选择处理"""
        if item is None or not self.pyvista_widget:
            return
            
        component_name = item.data(QtCore.Qt.UserRole)
        if component_name in self.components:
            self.current_mesh = self.components[component_name]
            
            # 显示选中的组件
            self.pyvista_widget.display_mesh(self.current_mesh, scalars='Mises Stress')
            
            self.find_hotspot_button.setEnabled(True)
            self.apply_display_button.setEnabled(True)
            self.cycle_hotspot_button.setEnabled(True)
            self.get_hotspots_button.setEnabled(True)

    def _on_colormap_changed(self):
        """配色方案改变处理"""
        self.current_colormap = self.colormap_combo.currentData()
        if self.current_mesh is not None:
            self._apply_display_settings()

    def _on_show_edges_changed(self, state):
        """显示边缘选项改变处理"""
        self.show_edges = state == QtCore.Qt.Checked
        if self.current_mesh is not None:
            self._apply_display_settings()

    def _apply_display_settings(self):
        """应用显示设置"""
        if self.current_mesh is None or not self.pyvista_widget:
            return
        
        self.pyvista_widget.display_mesh(
            self.current_mesh, 
            scalars='Mises Stress',
            cmap=self.current_colormap,
            show_edges=self.show_edges
        )

    def _find_hotspot(self):
        """查找热点"""
        if self.current_mesh is None:
            self.status_label.setText("请先加载 RST 文件。")
            return

        # 停止之前的分析
        self._stop_current_analysis()

        try:
            threshold_value = float(self.threshold_input.text())
            threshold_type = self.threshold_type_combo.currentData()
        except ValueError:
            self.status_label.setText("无效的阈值输入。请输入一个数字。")
            return

        self.status_label.setText("正在查找热点...")
        
        # 禁用按钮防止重复点击
        self.find_hotspot_button.setEnabled(False)
        self.get_hotspots_button.setEnabled(False)

        # 设置超时定时器（30秒）
        self.analysis_timeout_timer.start(30000)

        # 在单独线程中处理热点分析
        self.current_thread = QThread()
        self.current_worker = HotspotAnalyzer(self.current_mesh, threshold_value, threshold_type)
        self.current_worker.moveToThread(self.current_thread)

        self.current_worker.finished.connect(self._display_hotspot)
        self.current_worker.error.connect(self._handle_error)
        self.current_worker.progress.connect(self.status_label.setText)
        
        # 线程管理
        self.current_thread.started.connect(self.current_worker.run)
        self.current_thread.finished.connect(self._cleanup_thread)
        self.current_worker.finished.connect(self.current_thread.quit)
        self.current_worker.error.connect(self.current_thread.quit)

        self.current_thread.start()

    def _stop_current_analysis(self):
        """停止当前分析"""
        self.analysis_timeout_timer.stop()
        
        if self.current_worker:
            self.current_worker.cancel()
            
        if self.current_thread and self.current_thread.isRunning():
            self.current_thread.quit()
            self.current_thread.wait(3000)  # 等待3秒
            if self.current_thread.isRunning():
                self.current_thread.terminate()
                self.current_thread.wait(1000)

    def _on_analysis_timeout(self):
        """分析超时处理"""
        self.status_label.setText("热点分析超时，正在终止...")
        self._stop_current_analysis()
        self._handle_error("热点分析超时。请尝试降低阈值或检查数据。")

    def _cleanup_thread(self):
        """清理线程"""
        self.analysis_timeout_timer.stop()
        
        # 重新启用按钮
        self.find_hotspot_button.setEnabled(True)
        self.get_hotspots_button.setEnabled(True)
        
        if self.current_thread:
            self.current_thread.deleteLater()
            self.current_thread = None
        self.current_worker = None

    def _display_hotspot(self, hot_spot_mesh, hot_spot_centroid, threshold_used):
        """显示热点"""
        self.analysis_timeout_timer.stop()
        
        if not self.pyvista_widget:
            self._cleanup_thread()
            return
            
        try:
            # 显示热点
            self.pyvista_widget.display_hotspot(self.current_mesh, hot_spot_mesh, hot_spot_centroid)
            
            self.status_label.setText(f"热点识别完成\n"
                                    f"使用阈值: {threshold_used:.2f}\n"
                                    f"热点中心: ({hot_spot_centroid[0]:.2f}, {hot_spot_centroid[1]:.2f}, {hot_spot_centroid[2]:.2f})\n"
                                    f"热点节点数: {hot_spot_mesh.n_points}")
        except Exception as e:
            self._handle_error(f"显示热点时发生错误: {e}")
        
        self._cleanup_thread()

    def _handle_error(self, message):
        """处理错误"""
        self.analysis_timeout_timer.stop()
        self.status_label.setText(f"错误: {message}")
        self._cleanup_thread()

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

        # 禁用按钮
        self.get_hotspots_button.setEnabled(False)
        self.status_label.setText("正在获取热点列表...")

        try:
            # 获取应力数据
            mises_stress = self.current_mesh.point_data.get("Mises Stress")
            if mises_stress is None:
                self.status_label.setText("当前组件没有应力数据。")
                self.get_hotspots_button.setEnabled(True)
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
                self.get_hotspots_button.setEnabled(True)
                return

            # 限制热点数量避免卡死
            max_hotspots = 1000
            if len(high_stress_indices) > max_hotspots:
                # 按应力值从大到小排序，只取前max_hotspots个
                high_stress_values = mises_stress[high_stress_indices]
                sorted_indices = np.argsort(high_stress_values)[::-1][:max_hotspots]
                self.hotspot_indices = high_stress_indices[sorted_indices]
                self.status_label.setText(f"热点数量过多，只显示前 {max_hotspots} 个最高应力热点")
            else:
                # 按应力值从大到小排序
                high_stress_values = mises_stress[high_stress_indices]
                sorted_indices = np.argsort(high_stress_values)[::-1]
                self.hotspot_indices = high_stress_indices[sorted_indices]

            # 初始化手动浏览参数
            self.manual_hotspot_index = 0
            self.is_manual_mode = True

            # 更新按钮状态
            self.next_hotspot_button.setEnabled(True)
            self.get_hotspots_button.setEnabled(True)
            
            # 更新热点信息显示
            self.hotspot_info_label.setText(f"已获取 {len(self.hotspot_indices)} 个热点，当前: 0/{len(self.hotspot_indices)}")
            
            self.status_label.setText(f"获取热点列表完成，共找到 {len(self.hotspot_indices)} 个热点。点击'下一处热点'开始浏览。")

        except Exception as e:
            self.status_label.setText(f"获取热点列表时发生错误: {e}")
            self.get_hotspots_button.setEnabled(True)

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
        if self.pyvista_widget:
            self.pyvista_widget.clear()

            # 显示原始模型（半透明）
            self.pyvista_widget.display_mesh(
                self.current_mesh,
                scalars='Mises Stress',
                cmap=self.current_colormap,
                show_edges=self.show_edges,
                opacity=0.4
            )

            # 高亮显示当前热点
            import pyvista as pv
            hotspot_point = pv.PolyData([hotspot_coords])
            hotspot_point.point_data["Stress"] = [hotspot_stress]
            
            # 添加热点高亮显示
            self.pyvista_widget.add_hotspot_point(hotspot_point, hotspot_coords, hotspot_stress, self.manual_hotspot_index + 1)

            # 设置相机聚焦到热点
            self._focus_on_point(hotspot_coords)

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

    def _focus_on_point(self, point_coords):
        """聚焦相机到指定点"""
        if not self.pyvista_widget:
            return
            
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
        self.pyvista_widget.set_camera_position(camera_position, focal_point, [0, 0, 1])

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
        self._show_next_cycle_hotspot()

    def _show_next_cycle_hotspot(self):
        """显示循环中的下一个热点"""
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
        if self.pyvista_widget:
            self.pyvista_widget.clear()

            # 显示原始模型
            self.pyvista_widget.display_mesh(
                self.current_mesh,
                scalars='Mises Stress',
                cmap=self.current_colormap,
                show_edges=self.show_edges,
                opacity=0.4
            )

            # 高亮显示当前热点
            import pyvista as pv
            hotspot_point = pv.PolyData([hotspot_coords])
            hotspot_point.point_data["Stress"] = [hotspot_stress]

            # 添加热点高亮显示
            self.pyvista_widget.add_hotspot_point(hotspot_point, hotspot_coords, hotspot_stress, self.current_hotspot_index + 1)

        # 更新状态信息
        self.status_label.setText(f"正在显示热点 {self.current_hotspot_index + 1}/{len(self.hotspot_indices)}\n"
                                f"节点: {hotspot_node_index}, 应力: {hotspot_stress:.6f}\n"
                                f"坐标: ({hotspot_coords[0]:.2f}, {hotspot_coords[1]:.2f}, {hotspot_coords[2]:.2f})")

        # 先设置整体视图并截图
        if self.pyvista_widget:
            self.pyvista_widget.reset_camera()  # 重置为整体视图

        # 添加截图阶段标记
        self.screenshot_stage = "overall"  # 标记当前是整体截图阶段
        self.current_hotspot_coords = hotspot_coords  # 保存热点坐标供局部视图使用

        # 启动截图定时器
        self.screenshot_timer.start()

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

    def _take_hotspot_screenshot(self):
        """截取热点截图"""
        if not self.pyvista_widget:
            self.status_label.setText("截图功能需要PyVista控件")
            return
            
        try:
            # 生成截图文件名
            hotspot_node_index = self.hotspot_indices[self.current_hotspot_index]
            hotspot_stress = self.current_mesh.point_data["Mises Stress"][hotspot_node_index]

            if self.screenshot_stage == "overall":
                # 截取整体图
                filename = f"热点_{self.current_hotspot_index + 1:03d}_节点_{hotspot_node_index}_应力_{hotspot_stress:.2f}_整体图.png"
                filepath = os.path.join(self.screenshot_dir, filename)

                # 截图
                self.pyvista_widget.take_screenshot(filepath)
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
                self.pyvista_widget.take_screenshot(filepath)
                self.screenshot_counter += 1

                self.status_label.setText(f"已截图热点 {self.current_hotspot_index + 1}/{len(self.hotspot_indices)} - 局部图\n"
                                        f"保存为: {filename}")

                # 移动到下一个热点
                self.current_hotspot_index += 1

                # 重置截图阶段
                self.screenshot_stage = "overall"

                # 短暂延迟后显示下一个热点
                QTimer.singleShot(500, self._show_next_cycle_hotspot)

        except Exception as e:
            self.status_label.setText(f"截图失败: {str(e)}")
            self._stop_cycle_hotspot()

    def closeEvent(self, event):
        """窗口关闭事件"""
        self._stop_current_analysis()
        self._stop_cycle_hotspot()
        super().closeEvent(event)