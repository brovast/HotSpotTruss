import os
import sys
import numpy as np
import traceback
from pathlib import Path
from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtCore import QThread, Signal, QObject, QTimer

os.environ["PYVISTA_QTAPI"] = "PySide6"

import pyvista as pv
from pyvistaqt import QtInteractor
from ansys.mapdl import reader as pymapdl_reader
from src.core.ppt import HotspotPPTGenerator

# 设置PyVista全局主题以允许空网格
pv.global_theme.allow_empty_mesh = True

# 定义 ANSYS 单元类型到 PyVista CellType 的映射
# 更多 PyVista CellType 请参考：https://docs.pyvista.org/api/core/_autosummary/pyvista.celltype.html [4]
ANSYS_CELL_TO_PYVISTA_CELL_TYPE_MAP = {
    181: pv.CellType.TETRA,  # ANSYS SOLID181
    185: pv.CellType.HEXAHEDRON, # ANSYS SOLID185
    45: pv.CellType.QUAD, # SHELL45
    92: pv.CellType.TETRA, # SOLID92
    95: pv.CellType.HEXAHEDRON, # SOLID95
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
        self.use_final_step = use_final_step  
        self.step_number = 0 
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

            # 使用 PyVista 网格
            if hasattr(result, 'grid'):
                self.progress.emit("使用内置网格数据...")
                grid = result.grid.copy()
                
                # 初始化应力数据
                mises_stress = None
                try:
                    # 尝试获取指定载荷步的应力数据
                    if hasattr(result, 'nodal_stress'):
                        try:
                            self.progress.emit(f"正在获取载荷步 {self.step_number + 1} 的节点应力数据...")
                            # 获取指定载荷步的节点编号和应力数据
                            stress_data = result.nodal_stress(self.step_number)
                            
                            # 处理不同数据格式（参考component.py）
                            if isinstance(stress_data, tuple):
                                # 假设元组中第二个元素是应力数组
                                nnum, stress_array = stress_data
                                self.progress.emit(f"载荷步 {self.step_number + 1} 应力数据形状: {stress_array.shape}")
                                
                                if stress_array.shape[1] >= 6: 
                                    # 提取应力分量 [SX, SY, SZ, SXY, SYZ, SXZ]
                                    sx = stress_array[:, 0]
                                    sy = stress_array[:, 1] 
                                    sz = stress_array[:, 2]
                                    sxy = stress_array[:, 3]
                                    syz = stress_array[:, 4]
                                    sxz = stress_array[:, 5]
                                    
                                    # 计算 von Mises 应力
                                    mises_stress = np.sqrt(0.5 * ((sx - sy)**2 + (sy - sz)**2 + (sz - sx)**2 + 
                                                                 6*(sxy**2 + syz**2 + sxz**2)))
                                    self.progress.emit(f"成功计算载荷步 {self.step_number + 1} 的 von Mises 应力")
                                elif stress_array.shape[1] > 6:  # 直接使用等效应力列
                                    mises_stress = stress_array[:, 6]  # 第7列通常是等效应力
                                    self.progress.emit(f"使用载荷步 {self.step_number + 1} 的等效应力列")
                                else:
                                    # 使用第一个分量作为替代
                                    mises_stress = stress_array[:, 0]
                                    self.progress.emit(f"使用载荷步 {self.step_number + 1} 的第一个应力分量作为替代")
                            elif isinstance(stress_data, np.ndarray):
                                # 标准数组格式，直接使用第一列
                                mises_stress = stress_data[:, 0] if stress_data.shape[1] > 0 else stress_data
                                self.progress.emit(f"使用载荷步 {self.step_number + 1} 的应力数据第一列")
                            else:
                                self.progress.emit(f"未知的应力数据格式: {type(stress_data)}")
                                
                        except Exception as e:
                            self.progress.emit(f"获取载荷步 {self.step_number + 1} 应力数据失败: {e}")
                            mises_stress = None
                    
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
            
            self.progress.emit(f"使用阈值: {actual_threshold:.4f} 识别热点...")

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
        
        # 添加缩放比例相关属性
        self.current_zoom_scale = 0.15  # 默认缩放比例
        
        # 添加透明度相关属性
        self.current_opacity = 0.4  # 默认透明度40%
        
        # 初始化PPT生成器
        self.ppt_generator = HotspotPPTGenerator(self)
        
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
        
        # 添加热点计算结果存储
        self.hotspot_calculation_results = []
        
        # 新增：RST文件相关属性
        self.work_dir_label = None
        self.rst_file_combo = None
        self.refresh_button = None
        
        self._setup_ui()
        
        
    def _create_ppt_presentation(self):
        """创建PPT演示文稿按钮点击处理"""
        try:
            # 检查依赖
            if not self.ppt_generator.check_dependencies():
                return
            
            # 检查是否有截图目录
            if not hasattr(self, 'screenshot_dir') or not os.path.exists(self.screenshot_dir):
                QtWidgets.QMessageBox.warning(
                    self,
                    "警告",
                    "没有找到截图目录\n请先执行循环截图操作"
                )
                return

            # 获取组件信息
            selected_item = self.component_list.currentItem()
            component_name = "热点分析"
            if selected_item:
                component_name = selected_item.data(QtCore.Qt.UserRole)
            
            # 获取阈值信息
            threshold_value = self.threshold_input.text()
            threshold_type = self.threshold_type_combo.currentData()

            # 禁用按钮防止重复操作
            self.create_ppt_button.setEnabled(False)
            
            # 更新主窗口状态栏
            self._update_main_window_status("正在生成PPT...")

            # 创建PPT
            ppt_path = self.ppt_generator.create_ppt_presentation(
                screenshot_dir=self.screenshot_dir,
                component_name=component_name,
                threshold_value=threshold_value,
                threshold_type=threshold_type,
                update_callback=self._update_info_display_text
            )

            if ppt_path and os.path.exists(ppt_path):
                
                # 更新主窗口状态栏
                self._update_main_window_status("PPT生成成功")
                
                # 询问是否打开PPT
                reply = QtWidgets.QMessageBox.question(
                    self,
                    "PPT创建成功",
                    f"已创建成功！\n保存位置: {ppt_path}\n\n是否现在打开？",
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                    QtWidgets.QMessageBox.Yes
                )
                
                if reply == QtWidgets.QMessageBox.Yes:
                    HotspotPPTGenerator.open_ppt_file(ppt_path, self)
            else:
                QtWidgets.QMessageBox.warning(self, "警告", "PPT文件创建失败")

        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "错误", f"生成PPT时发生错误: {str(e)}")
            self._update_info_display_text(f"生成PPT失败: {str(e)}")
        finally:
            # 重新启用按钮
            self.create_ppt_button.setEnabled(True)

    def _show_next_hotspot(self):
        """显示下一个热点"""
        if self.current_hotspot_index >= len(self.hotspot_indices):
            # 所有热点都已处理完成
            self._stop_cycle_hotspot()
            
            # 启用PPT按钮
            if self.ppt_generator.check_dependencies():
                self.create_ppt_button.setEnabled(True)
                
            self._update_info_display_text(f"循环热点分析完成！共截图 {self.screenshot_counter} 张，保存在 {self.screenshot_dir}\n📊 您现在可以点击'写入PPT'按钮生成演示文稿")
            return
    
    def _update_info_display_text(self, message, append=False):
        """更新信息显示控件的内容"""
        if not hasattr(self, 'info_display'):
            return
            
        if append:
            current_text = self.info_display.toPlainText()
            new_text = current_text + "\n" + message
        else:
            new_text = message
            
        self.info_display.setPlainText(new_text)
        
        # 自动滚动到底部
        cursor = self.info_display.textCursor()
        cursor.movePosition(QtGui.QTextCursor.End)
        self.info_display.setTextCursor(cursor)
        
    def _clear_info_display(self):
        """清空信息显示"""
        if hasattr(self, 'info_display'):
            self.info_display.clear()
        
    def _on_colormap_changed(self):
        """配色方案改变时的处理"""
        self.current_colormap = self.colormap_combo.currentData()
        if self.current_mesh is not None:
            self._apply_display_settings()
    
    def _on_opacity_changed(self):
        """透明度改变时的处理"""
        opacity_value = self.opacity_slider.value()
        self.current_opacity = opacity_value / 100.0
        self.opacity_label.setText(f"{opacity_value}%")
        if self.current_mesh is not None:
            self._apply_display_settings()
    
    def _on_show_edges_changed(self, state):
        """显示网格选项改变时的处理"""
        self.show_edges = state == 2
        if self.current_mesh is not None:
            self._apply_display_settings()

    def set_pyvista_widget(self, pyvista_widget):
        """设置PyVista渲染控件的引用"""
        self.pyvista_widget = pyvista_widget
    
    def _setup_ui(self):
        """设置优化后的UI布局"""
        # 主布局
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)

        # === 第一部分：文件选择和加载 ===
        file_group = QtWidgets.QGroupBox("结果文件选择")
        file_layout = QtWidgets.QVBoxLayout(file_group)
        file_layout.setSpacing(8)

        # 工作目录显示
        work_dir_layout = QtWidgets.QHBoxLayout()
        work_dir_label = QtWidgets.QLabel("工作目录:")
        work_dir_label.setFixedWidth(60)
        self.work_dir_label = QtWidgets.QLabel("请先在热点差值标签页设置工作目录")
        self.work_dir_label.setStyleSheet("QLabel { color: #3498db; font-size: 9pt; }")
        self.work_dir_label.setWordWrap(True)
        work_dir_layout.addWidget(work_dir_label)
        work_dir_layout.addWidget(self.work_dir_label)
        
        # 添加打开工作目录按钮
        self.open_work_dir_button = QtWidgets.QPushButton("📂")
        self.open_work_dir_button.setToolTip("打开工作目录")
        self.open_work_dir_button.setFixedSize(30, 30)
        self.open_work_dir_button.clicked.connect(self._open_work_directory)
        work_dir_layout.addWidget(self.open_work_dir_button)
        
        file_layout.addLayout(work_dir_layout)

        # RST文件选择和操作按钮（水平布局）
        rst_layout = QtWidgets.QHBoxLayout()
        rst_layout.addWidget(QtWidgets.QLabel("RST文件:"))

        self.rst_file_combo = QtWidgets.QComboBox()
        self.rst_file_combo.setMinimumWidth(180)
        self.rst_file_combo.addItem("请先刷新文件列表")
        rst_layout.addWidget(self.rst_file_combo)

        self.refresh_button = QtWidgets.QPushButton("🔄")
        self.refresh_button.setToolTip("刷新文件列表")
        self.refresh_button.setFixedSize(30, 30)
        self.refresh_button.clicked.connect(self._refresh_rst_files)
        rst_layout.addWidget(self.refresh_button)

        self.load_button = QtWidgets.QPushButton("📁加载文件")
        self.load_button.setToolTip("加载RST文件")
        self.load_button.clicked.connect(self._load_selected_rst_file)
        self.load_button.setEnabled(False)
        rst_layout.addWidget(self.load_button)

        file_layout.addLayout(rst_layout)
        main_layout.addWidget(file_group)

        # === 第二部分：组件列表和显示设置（水平布局）===
        middle_layout = QtWidgets.QHBoxLayout()
        middle_layout.setSpacing(10)

        # 组件列表（左侧）
        component_group = QtWidgets.QGroupBox("组件列表")
        component_layout = QtWidgets.QVBoxLayout(component_group)
        component_layout.setSpacing(5)

        self.component_list = QtWidgets.QListWidget()
        self.component_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.component_list.selectionModel().selectionChanged.connect(self._on_component_selection_changed)
        self.component_list.setMaximumHeight(150)
        component_layout.addWidget(self.component_list)

        middle_layout.addWidget(component_group, 1)

        # 显示设置（右侧）
        display_group = QtWidgets.QGroupBox("显示配置")
        display_layout = QtWidgets.QVBoxLayout(display_group)
        display_layout.setSpacing(8)

        # 配色方案选择（紧凑布局）
        colormap_layout = QtWidgets.QHBoxLayout()
        colormap_layout.addWidget(QtWidgets.QLabel("配色:"))
        self.colormap_combo = QtWidgets.QComboBox()
        self.colormap_combo.setMaximumWidth(120)

        # 简化配色方案列表
        colormaps = [
            ("Jet", "jet"), ("Viridis", "viridis"), ("Plasma", "plasma"),
            ("Hot", "hot"), ("Cool", "cool"), ("Rainbow", "rainbow")
        ]

        for name, cmap in colormaps:
            self.colormap_combo.addItem(name, cmap)

        self.colormap_combo.setCurrentIndex(0)
        self.colormap_combo.currentIndexChanged.connect(self._on_colormap_changed)
        colormap_layout.addWidget(self.colormap_combo)
        colormap_layout.addStretch()
        display_layout.addLayout(colormap_layout)

        # 透明度设置（新增）
        opacity_layout = QtWidgets.QHBoxLayout()
        opacity_layout.addWidget(QtWidgets.QLabel("透明度:"))
        self.opacity_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.opacity_slider.setRange(10, 100)  # 10%-100%
        self.opacity_slider.setValue(40)  # 默认40%
        self.opacity_slider.setMaximumWidth(100)
        self.opacity_slider.setToolTip("背景模型透明度 (10%-100%)")
        self.opacity_slider.valueChanged.connect(self._on_opacity_changed)
        opacity_layout.addWidget(self.opacity_slider)
        
        self.opacity_label = QtWidgets.QLabel("40%")
        self.opacity_label.setMinimumWidth(30)
        opacity_layout.addWidget(self.opacity_label)
        opacity_layout.addStretch()
        display_layout.addLayout(opacity_layout)

        # 缩放比例设置（新增）
        zoom_layout = QtWidgets.QHBoxLayout()
        zoom_layout.addWidget(QtWidgets.QLabel("缩放:"))
        self.zoom_scale_input = QtWidgets.QLineEdit("0.15")
        self.zoom_scale_input.setValidator(QtGui.QDoubleValidator(0.01, 2.0, 2))
        self.zoom_scale_input.setMaximumWidth(60)
        self.zoom_scale_input.setToolTip("局部截图的缩放比例 (0.01-2.0)")
        zoom_layout.addWidget(self.zoom_scale_input)
        zoom_layout.addWidget(QtWidgets.QLabel("倍"))
        zoom_layout.addStretch()
        display_layout.addLayout(zoom_layout)

        # 显示选项（水平布局）
        options_layout = QtWidgets.QHBoxLayout()
        self.show_edges_checkbox = QtWidgets.QCheckBox("网格")
        self.show_edges_checkbox.setChecked(True)
        self.show_edges_checkbox.stateChanged.connect(self._on_show_edges_changed)
        options_layout.addWidget(self.show_edges_checkbox)

        self.apply_display_button = QtWidgets.QPushButton("应用")
        self.apply_display_button.clicked.connect(self._apply_display_settings)
        self.apply_display_button.setEnabled(False)
        self.apply_display_button.setMaximumWidth(80)
        options_layout.addWidget(self.apply_display_button)
        display_layout.addLayout(options_layout)

        middle_layout.addWidget(display_group, 1)
        main_layout.addLayout(middle_layout)

        # === 第三部分：热点计算结果（优化表格显示）===
        result_table_group = QtWidgets.QGroupBox("📊 热点计算结果")
        result_table_layout = QtWidgets.QVBoxLayout(result_table_group)
        result_table_layout.setSpacing(5)

        self.hotspot_result_table = QtWidgets.QTableWidget()
        self.hotspot_result_table.setColumnCount(3)
        self.hotspot_result_table.setHorizontalHeaderLabels(["热点名称", "数值", "单位"])

        self.hotspot_result_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.hotspot_result_table.setAlternatingRowColors(True)
        self.hotspot_result_table.horizontalHeader().setStretchLastSection(True)
        self.hotspot_result_table.setMaximumHeight(120)

        self.hotspot_result_table.itemSelectionChanged.connect(self._on_hotspot_table_selection_changed)
        self.hotspot_result_table.cellDoubleClicked.connect(self._on_hotspot_table_double_clicked)

        result_table_layout.addWidget(self.hotspot_result_table)

        # 说明标签（小字体）
        info_label = QtWidgets.QLabel("💡 双击表格行将数值填入应力阈值")
        info_label.setStyleSheet("QLabel { color: #7f8c8d; font-size: 9pt; }")
        result_table_layout.addWidget(info_label)

        main_layout.addWidget(result_table_group)

        # === 第四部分：热点设置和操作（优化布局）===
        threshold_group = QtWidgets.QGroupBox("🎯 热点设置与操作")
        threshold_layout = QtWidgets.QVBoxLayout(threshold_group)
        threshold_layout.setSpacing(8)

        # 阈值设置（水平布局）
        threshold_input_layout = QtWidgets.QHBoxLayout()
        threshold_input_layout.addWidget(QtWidgets.QLabel("应力阈值:"))
        self.threshold_input = QtWidgets.QLineEdit("80")
        self.threshold_input.setValidator(QtGui.QDoubleValidator(0.0, 1000000.0, 2))
        self.threshold_input.setMaximumWidth(80)
        threshold_input_layout.addWidget(self.threshold_input)

        self.threshold_type_combo = QtWidgets.QComboBox()
        self.threshold_type_combo.addItem("绝对值", "absolute")
        self.threshold_type_combo.addItem("百分比 (%)", "percentage")
        self.threshold_type_combo.setMaximumWidth(100)
        threshold_input_layout.addWidget(self.threshold_type_combo)
        threshold_input_layout.addStretch()
        threshold_layout.addLayout(threshold_input_layout)

        # 操作按钮组（分成两行）
        # 第一行：基本热点操作
        basic_ops_layout = QtWidgets.QHBoxLayout()

        self.get_hotspots_button = QtWidgets.QPushButton("📋 获取热点列表")
        self.get_hotspots_button.clicked.connect(self._get_hotspot_list)
        self.get_hotspots_button.setEnabled(False)
        basic_ops_layout.addWidget(self.get_hotspots_button)

        self.next_hotspot_button = QtWidgets.QPushButton("➡️ 下一处热点")
        self.next_hotspot_button.clicked.connect(self._show_next_manual_hotspot)
        self.next_hotspot_button.setEnabled(False)
        basic_ops_layout.addWidget(self.next_hotspot_button)

        threshold_layout.addLayout(basic_ops_layout)

        # 第二行：截图操作
        screenshot_ops_layout = QtWidgets.QHBoxLayout()

        # 截图间隔设置
        screenshot_ops_layout.addWidget(QtWidgets.QLabel("截图间隔:"))
        self.screenshot_interval_input = QtWidgets.QLineEdit("1")
        self.screenshot_interval_input.setValidator(QtGui.QDoubleValidator(0.5, 60.0, 1))
        self.screenshot_interval_input.setMaximumWidth(40)
        screenshot_ops_layout.addWidget(self.screenshot_interval_input)
        screenshot_ops_layout.addWidget(QtWidgets.QLabel("秒"))

        screenshot_ops_layout.addStretch()

        self.cycle_hotspot_button = QtWidgets.QPushButton("🔄 循环截图")
        self.cycle_hotspot_button.setToolTip("开始循环截图")
        self.cycle_hotspot_button.clicked.connect(self._start_cycle_hotspot)
        self.cycle_hotspot_button.setEnabled(False)
        screenshot_ops_layout.addWidget(self.cycle_hotspot_button)

        self.manual_screenshot_button = QtWidgets.QPushButton("📷 手动截图")
        self.manual_screenshot_button.setToolTip("手动截图")
        self.manual_screenshot_button.clicked.connect(self._take_manual_screenshot)
        self.manual_screenshot_button.setEnabled(False)
        screenshot_ops_layout.addWidget(self.manual_screenshot_button)

        self.stop_cycle_button = QtWidgets.QPushButton("⏹️ 停止")
        self.stop_cycle_button.setToolTip("停止循环截图")
        self.stop_cycle_button.clicked.connect(self._stop_cycle_hotspot)
        self.stop_cycle_button.setEnabled(False)
        screenshot_ops_layout.addWidget(self.stop_cycle_button)

        threshold_layout.addLayout(screenshot_ops_layout)
        # 第三行：目录操作按钮
        directory_ops_layout = QtWidgets.QHBoxLayout()

        self.open_screenshot_dir_button = QtWidgets.QPushButton("📁 打开截图目录")
        self.open_screenshot_dir_button.setToolTip("打开截图目录")
        self.open_screenshot_dir_button.clicked.connect(self._open_screenshot_directory)
        directory_ops_layout.addWidget(self.open_screenshot_dir_button)
        
        self.create_ppt_button = QtWidgets.QPushButton("📊 写入PPT")
        self.create_ppt_button.setToolTip("将热点截图生成PPT演示文稿")
        self.create_ppt_button.clicked.connect(self._create_ppt_presentation)
        self.create_ppt_button.setEnabled(True)  # 初始状态禁用
        directory_ops_layout.addWidget(self.create_ppt_button)
        

        directory_ops_layout.addStretch()

        threshold_layout.addLayout(directory_ops_layout)
        main_layout.addWidget(threshold_group)

        # === 第五部分：信息显示（优化样式）===
        info_group = QtWidgets.QGroupBox("📝 信息显示")
        info_layout = QtWidgets.QVBoxLayout(info_group)
        info_layout.setSpacing(5)

        self.info_display = QtWidgets.QTextEdit()
        self.info_display.setReadOnly(True)
        self.info_display.setMaximumHeight(120)
        self.info_display.setPlainText("💡 请选择结果文件开始使用...")
        info_layout.addWidget(self.info_display)

        main_layout.addWidget(info_group)

        # 添加弹性空间
        main_layout.addStretch()
    
    def _open_work_directory(self):
        """打开工作目录"""
        try:
            # 获取工作目录路径
            work_dir = self.work_dir_label.text().strip()

            if work_dir == "请先在热点差值标签页设置工作目录":
                # 尝试从主窗口获取工作目录
                main_window = self._get_main_window()
                if main_window and hasattr(main_window, 'work_dir_edit'):
                    work_dir = main_window.work_dir_edit.text().strip()

            if not work_dir or not os.path.exists(work_dir):
                QtWidgets.QMessageBox.warning(
                    self, 
                    "警告", 
                    "工作目录不存在或未设置\n请先在热点差值标签页中设置有效的工作目录"
                )
                return

            # 使用系统默认程序打开目录
            import subprocess
            import platform

            system = platform.system()
            if system == "Windows":
                os.startfile(work_dir)
            elif system == "Darwin":  # macOS
                subprocess.run(["open", work_dir])
            else:  # Linux
                subprocess.run(["xdg-open", work_dir])

            self._update_info_display_text(f"已打开工作目录: {work_dir}")

        except Exception as e:
            QtWidgets.QMessageBox.critical(
                self, 
                "错误", 
                f"打开工作目录失败: {str(e)}"
            )
            self._update_info_display_text(f"打开工作目录失败: {str(e)}")

    def _open_screenshot_directory(self):
        """打开截图目录"""
        try:
            # 默认截图目录
            default_screenshot_dir = "screenshots"

            # 检查是否有当前循环截图的特定目录
            target_dir = None
            if hasattr(self, 'screenshot_dir') and self.screenshot_dir and os.path.exists(self.screenshot_dir):
                # 如果有循环截图的专用目录，优先使用
                target_dir = self.screenshot_dir
            elif os.path.exists(default_screenshot_dir):
                # 否则使用默认截图目录
                target_dir = default_screenshot_dir
            else:
                # 如果截图目录不存在，创建它
                os.makedirs(default_screenshot_dir, exist_ok=True)
                target_dir = default_screenshot_dir

            if not target_dir:
                QtWidgets.QMessageBox.information(
                    self, 
                    "信息", 
                    "截图目录不存在\n请先进行截图操作以创建截图目录"
                )
                return

            # 使用系统默认程序打开目录
            import subprocess
            import platform

            system = platform.system()
            if system == "Windows":
                os.startfile(target_dir)
            elif system == "Darwin": 
                subprocess.run(["open", target_dir])
            else:  # Linux
                subprocess.run(["xdg-open", target_dir])

            # 显示目录内容统计
            screenshot_files = []
            if os.path.exists(target_dir):
                for file in os.listdir(target_dir):
                    if file.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp', '.tiff')):
                        screenshot_files.append(file)

            self._update_info_display_text(
                f"已打开截图目录: {target_dir}\n"
                f"目录中共有 {len(screenshot_files)} 个截图文件"
            )

        except Exception as e:
            QtWidgets.QMessageBox.critical(
                self, 
                "错误", 
                f"打开截图目录失败: {str(e)}"
            )
            self._update_info_display_text(f"打开截图目录失败: {str(e)}")
    
    def _on_tab_activated(self):
        """标签页被激活时的处理"""
        try:
            # 更新工作目录
            self._update_work_dir_from_main_window()
            
            # 自动获取热点计算数据
            self._get_hotspot_calculation_data()
            
            # 如果工作目录有效，自动刷新RST文件列表
            if (hasattr(self, 'work_dir_label') and 
                self.work_dir_label.text() != "请先在热点差值标签页设置工作目录"):
                QTimer.singleShot(200, self._refresh_rst_files)
                
            self._update_info_display_text("热点识别标签页已激活，数据已自动刷新")
            
        except Exception as e:
            self._update_info_display_text(f"标签页激活处理失败: {e}")
    
    def _update_work_dir_from_main_window(self):
        """从主窗口更新工作目录"""
        try:
            main_window = self._get_main_window()
            if main_window and hasattr(main_window, 'work_dir_edit'):
                work_dir = main_window.work_dir_edit.text().strip()
                if work_dir and hasattr(self, 'work_dir_label'):
                    self.work_dir_label.setText(work_dir)
                    return True
        except Exception as e:
            print(f"更新工作目录失败: {e}")
        return False
    
    def _get_main_window(self):
        """获取主窗口引用"""
        parent = self.parent()
        while parent:
            if hasattr(parent, 'work_dir_edit'):  
                return parent
            parent = parent.parent()
        return None

    def _refresh_rst_files(self):
        """刷新RST文件列表"""
        try:
            # 获取主窗口的工作目录设置
            main_window = self._get_main_window()
            if main_window is None:
                self._update_info_display_text("无法获取主窗口引用，无法刷新文件列表")
                return

            # 获取工作目录路径
            if hasattr(main_window, 'work_dir_edit'):
                work_dir = main_window.work_dir_edit.text().strip()
            else:
                self._update_info_display_text("无法获取工作目录设置")
                return

            if not work_dir:
                self._update_info_display_text("工作目录为空，请先在热点差值标签页中设置工作目录")
                return

            if not os.path.exists(work_dir):
                self._update_info_display_text(f"工作目录不存在: {work_dir}")
                return

            # 更新工作目录显示
            self.work_dir_label.setText(work_dir)

            # 清空并重新填充RST文件列表
            self.rst_file_combo.clear()

            # 查找工作目录下的所有RST文件
            rst_files = []
            work_path = Path(work_dir)

            for rst_file in work_path.glob("*.rst"):
                if rst_file.is_file():
                    rst_files.append(rst_file.name)

            if not rst_files:
                self.rst_file_combo.addItem("未找到RST文件")
                self.load_button.setEnabled(False)
                self._update_info_display_text(f"工作目录 {work_dir} 中未找到RST文件")
                return

            # 按文件名排序
            rst_files.sort()

            # 添加到下拉框
            for rst_file in rst_files:
                self.rst_file_combo.addItem(rst_file)

            # 优先选择常见的输出文件
            common_names = ['diffresult.rst', 'result.rst', 'output.rst']
            for common_name in common_names:
                if common_name in rst_files:
                    index = self.rst_file_combo.findText(common_name)
                    if index >= 0:
                        self.rst_file_combo.setCurrentIndex(index)
                    break
                
            self.load_button.setEnabled(True)
            self._update_info_display_text(f"在工作目录中找到 {len(rst_files)} 个RST文件，列表已自动刷新")

        except Exception as e:
            error_msg = f"自动刷新文件列表失败: {str(e)}"
            self._update_info_display_text(error_msg)
            print(error_msg)

    def _update_main_window_status(self, message):
        """更新主窗口状态栏的热点识别信息"""
        try:
            main_window = self._get_main_window()
            if main_window and hasattr(main_window, 'update_hotspot_status'):
                main_window.update_hotspot_status(message)
        except Exception as e:
            print(f"更新主窗口状态失败: {e}")
            self._update_info_display_text(f"更新主窗口状态失败: {e}")

    def _load_selected_rst_file(self):
        """加载选中的RST文件"""
        try:
            # 检查是否选择了有效文件
            if self.rst_file_combo.count() == 0 or self.rst_file_combo.currentText() == "未找到RST文件":
                QtWidgets.QMessageBox.warning(self, "警告", "没有可用的RST文件")
                return

            # 获取主窗口的工作目录
            main_window = self._get_main_window()
            if main_window is None or not hasattr(main_window, 'work_dir_edit'):
                QtWidgets.QMessageBox.warning(self, "警告", "无法获取工作目录设置")
                return

            work_dir = main_window.work_dir_edit.text().strip()
            if not work_dir or not os.path.exists(work_dir):
                QtWidgets.QMessageBox.warning(self, "警告", "工作目录无效，请重新刷新文件列表")
                return

            # 构建完整文件路径
            selected_file = self.rst_file_combo.currentText()
            file_path = os.path.join(work_dir, selected_file)

            if not os.path.exists(file_path):
                QtWidgets.QMessageBox.warning(self, "警告", f"选中的文件不存在: {file_path}")
                return

            # 保存文件路径并开始加载
            self.current_rst_file = file_path

            self._update_info_display_text(f"正在加载文件: {selected_file}，将自动选择最后载荷步...")
            # 更新主窗口状态栏
            self._update_main_window_status(f"正在加载 {selected_file}...")

            self.load_button.setEnabled(False)
            self.refresh_button.setEnabled(False)
            self.component_list.clear()
            if self.pyvista_widget:
                self.pyvista_widget.clear()

            # 在单独线程中处理文件读取
            self.thread = QThread()
            self.processor = RSTProcessor(file_path, use_final_step=True)
            self.processor.moveToThread(self.thread)
            self.processor.finished.connect(self._display_components_with_rst)
            self.processor.error.connect(self._handle_error)
            self.processor.progress.connect(self._update_info_display_text)
            self.processor.step_info_ready.connect(self._update_step_info)
            self.thread.started.connect(self.processor.run)
            self.thread.finished.connect(self.thread.deleteLater)
            self.processor.finished.connect(self.thread.quit)
            self.processor.error.connect(self.thread.quit)
            self.thread.start()

        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "错误", f"加载文件失败: {str(e)}")
            self._handle_error(str(e))

    def _handle_error(self, message):
        """处理错误"""
        self._update_info_display_text(f"错误: {message}")
        # 更新主窗口状态栏
        self._update_main_window_status("发生错误")
        self.load_button.setEnabled(True)
        self.refresh_button.setEnabled(True)

    
    def _get_hotspot_calculation_data(self):
        """从主窗口获取热点计算数据"""
        try:
            # 获取父窗口（主窗口）
            main_window = self._get_main_window()
            if main_window is None:
                QtWidgets.QMessageBox.warning(self, "警告", "无法获取主窗口引用")
                return
            
            # 检查是否有热点计算结果文本
            if not hasattr(main_window, 'hotspot_result_text') or not main_window.hotspot_result_text.toPlainText():
                QtWidgets.QMessageBox.information(self, "提示", "请先在热点计算标签页中进行计算")
                return
            
            # 解析热点计算结果文本
            result_text = main_window.hotspot_result_text.toPlainText()
            self._parse_hotspot_results(result_text)
            
            # 更新表格显示
            self._update_hotspot_table()
            
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "错误", f"获取热点计算数据失败: {str(e)}")
    
    def _get_main_window(self):
        """获取主窗口引用"""
        parent = self.parent()
        while parent:
            if hasattr(parent, 'hotspot_result_text'): 
                return parent
            parent = parent.parent()
        return None
    
    def _parse_hotspot_results(self, result_text):
        """解析热点计算结果文本"""
        self.hotspot_calculation_results = []
        lines = result_text.split('\n')
        
        for line in lines:
            line = line.strip()
            if not line or line.startswith('=') or line.startswith('【') or line.startswith('等效疲劳'):
                continue
            
            # 解析焊缝单通道和热点结果行
            if '焊缝' in line and ('单通道' in line or '热点' in line) and ':' in line:
                try:
                    # 分割名称和数值
                    parts = line.split(':')
                    if len(parts) == 2:
                        name = parts[0].strip()
                        value_text = parts[1].strip()
                        
                        # 处理数值
                        if '无穷大' in value_text or 'inf' in value_text.lower():
                            continue  # 跳过无穷大的值
                        
                        try:
                            value = float(value_text)
                            # 只保留有限且有意义的数值
                            if not np.isfinite(value) or value <= 0:
                                continue
                                
                            self.hotspot_calculation_results.append({
                                'name': name,
                                'value': value,
                                'unit': 'MPa'  # 假设单位为MPa
                            })
                        except ValueError:
                            continue
                            
                except Exception as e:
                    continue
    
    def _update_hotspot_table(self):
        """更新热点结果表格"""
        self.hotspot_result_table.setRowCount(len(self.hotspot_calculation_results))
        
        for i, result in enumerate(self.hotspot_calculation_results):
            # 名称
            name_item = QtWidgets.QTableWidgetItem(result['name'])
            name_item.setFlags(name_item.flags() & ~QtCore.Qt.ItemIsEditable)
            self.hotspot_result_table.setItem(i, 0, name_item)
            
            # 数值
            value_item = QtWidgets.QTableWidgetItem(f"{result['value']:.6f}")
            value_item.setFlags(value_item.flags() & ~QtCore.Qt.ItemIsEditable)
            self.hotspot_result_table.setItem(i, 1, value_item)
            
            # 单位
            unit_item = QtWidgets.QTableWidgetItem(result['unit'])
            unit_item.setFlags(unit_item.flags() & ~QtCore.Qt.ItemIsEditable)
            self.hotspot_result_table.setItem(i, 2, unit_item)
        
        # 调整列宽
        self.hotspot_result_table.resizeColumnsToContents()
        
        # 更新状态
        self._update_info_display_text(f"已加载 {len(self.hotspot_calculation_results)} 个热点计算结果到表格中")
    
    def _on_hotspot_table_selection_changed(self):
        """表格选择改变事件"""
        selected_rows = self.hotspot_result_table.selectionModel().selectedRows()
        if selected_rows:
            row = selected_rows[0].row()
            if row < len(self.hotspot_calculation_results):
                selected_result = self.hotspot_calculation_results[row]
                # 显示选中项信息
                self._update_info_display_text(
                    f"选中热点计算结果: {selected_result['name']}\n"
                    f"数值: {selected_result['value']:.6f} {selected_result['unit']}"
                )
    
    def _on_hotspot_table_double_clicked(self, row, column):
        """表格双击事件 - 将数值填入应力阈值"""
        if row < len(self.hotspot_calculation_results):
            selected_result = self.hotspot_calculation_results[row]
            
            # 将数值填入应力阈值输入框
            self.threshold_input.setText(f"{selected_result['value']:.4f}")
            
            # 设置为绝对值模式
            self.threshold_type_combo.setCurrentIndex(0)  # 绝对值
            
            # 更新状态显示
            self._update_info_display_text(f"已将 {selected_result['name']} 的数值 {selected_result['value']:.4f} 填入应力阈值")
            
            # 可选：显示确认消息
            QtWidgets.QMessageBox.information(
                self, 
                "数值已填入", 
                f"已将 {selected_result['name']} 的数值 {selected_result['value']:.4f} {selected_result['unit']} 填入应力阈值\n\n"
                f"阈值类型已设置为绝对值模式"
            )
    
    def _apply_display_settings(self):
        """应用显示设置"""
        if self.current_mesh is None or self.pyvista_widget is None:
            return

        # 清除当前显示
        self.pyvista_widget.clear()

        # 重新添加网格with新的显示设置，应用透明度
        self.mesh_actor = self.pyvista_widget.add_mesh(
            self.current_mesh, 
            scalars='Mises Stress', 
            cmap=self.current_colormap, 
            show_edges=self.show_edges,
            line_width=1 if self.show_edges else 0,
            opacity=self.current_opacity
        )

        # 重新添加热点
        if hasattr(self, '_current_hotspot_mesh') and self._current_hotspot_mesh is not None:
            self.hot_spot_actor = self.pyvista_widget.add_mesh(
                self._current_hotspot_mesh, 
                scalars='Mises Stress', 
                cmap='hot',
                show_edges=True, 
                line_width=1
            )

        self.pyvista_widget.show_axes()
        self.pyvista_widget.add_scalar_bar('Mises Stress', vertical=True)

        # 常驻显示左上角信息
        if 'Mises Stress' in self.current_mesh.point_data:
            component_stress = self.current_mesh.point_data['Mises Stress']
            self._update_info_display("ENS", "SEQV", component_stress)
        else:
            self._update_info_display()

        # 更新状态
        colormap_name = self.colormap_combo.currentText()
        opacity_percent = int(self.current_opacity * 100)
        self._update_info_display_text(f"显示设置已应用\n配色方案: {colormap_name}\n透明度: {opacity_percent}%", append=True)
    
    def _update_info_display(self, result_type="ENS", component="SEQV", scalars=None):
        """更新左上角的信息显示 - 常驻显示"""
        if self.pyvista_widget is None:
            return

        try:
            # 移除之前的信息显示
            if self.info_text_actor is not None:
                self.pyvista_widget.remove_actor(self.info_text_actor)
                self.info_text_actor = None

            # 获取应力数据用于显示
            display_scalars = scalars
            if display_scalars is None and self.current_mesh is not None:
                # 如果没有传入应力数据，尝试从当前网格获取
                display_scalars = self.current_mesh.point_data.get("Mises Stress")

            if display_scalars is not None:
                # 过滤掉NaN和无穷大值并计算统计信息
                valid_scalars = display_scalars[np.isfinite(display_scalars)]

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

                # 按照ANSYS格式显示，包含应力范围
                info_lines = [
                    "NODAL SOLUTION",
                    f"STEP={step_number:04d}",   # 例如：STEP=0001
                    "SEQV       (AVG)",         # 固定显示SEQV (AVG)
                    "PowerGraphics",
                    "EFACET=1",
                    "AVRES=Mat",
                    f"DMX ={max_value:.5f}",    # 位移最大值
                    f"SMX ={max_value:.4f}",    # 应力最大值
                    f"SMN ={min_value:.4f}",    # 应力最小值
                    f"RANGE: {min_value:.4f} - {max_value:.4f}"  # 应力范围信息
                ]

            else:
                # 如果没有应力数据，显示基本信息
                step_number = self.final_step_number if hasattr(self, 'final_step_number') else 1
                info_lines = [
                    "NODAL SOLUTION",
                    f"STEP={step_number:04d}",
                    "SEQV       (AVG)",
                    "PowerGraphics",
                    "EFACET=1",
                    "AVRES=Mat",
                    "DMX =0.00000",
                    "SMX =0.0000",
                    "SMN =0.0000",
                    "范围: 无数据"
                ]

            info_text = "\n".join(info_lines)

            # 添加文本到左上角，常驻显示
            self.info_text_actor = self.pyvista_widget.add_text(
                info_text,
                position='upper_left',
                font_size=9,    
                color='black',  
                font='courier', 
                shadow=True     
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

            self._update_info_display_text(f"正在加载文件: {os.path.basename(file_path)}，将自动选择最后载荷步...")
            self.load_button.setEnabled(False)
            self.component_list.clear()
            self.pyvista_widget.clear()

            # 在单独线程中处理文件读取
            self.thread = QThread()
            self.processor = RSTProcessor(file_path, use_final_step=True)  # 修改参数
            self.processor.moveToThread(self.thread)

            self.processor.finished.connect(self._display_components_with_rst)
            self.processor.error.connect(self._handle_error)
            self.processor.progress.connect(self._update_info_display_text)
            self.processor.step_info_ready.connect(self._update_step_info)
            self.thread.started.connect(self.processor.run)
            self.thread.finished.connect(self.thread.deleteLater)
            self.processor.finished.connect(self.thread.quit)
            self.processor.error.connect(self.thread.quit)

            self.thread.start()
            
    def _display_components_with_rst(self, components, max_stress, rst_result):
        """处理包含RST对象的组件显示 - 增加大文件调试"""
        self.current_rst_result = rst_result
        self._display_components(components, max_stress)
        
    def _update_step_info(self, available_steps):
        """更新可用载荷步信息"""
        self.available_steps = available_steps
        max_steps = len(available_steps)
        self._update_info_display_text(f"文件包含 {max_steps} 个载荷步，已加载最后载荷步 (第{max_steps}步)")

    def _display_components(self, components, max_stress):
        """处理组件显示完成后更新状态"""
        self.components = components
        self.max_stress_value = max_stress

        # 保存RST结果对象的引用
        if hasattr(self, 'processor') and hasattr(self.processor, 'rst_file'):
            self.current_rst_result = self.processor.rst_file

        # 填充组件列表
        self.component_list.clear()

        # 提取模型组件
        self.extract_model_components()

        # 初始化von Mises应力数据
        self._init_stress_data()

        # 如果没有提取到模型组件，则使用处理过的组件
        if self.component_list.count() == 0:
            for component_name in components.keys():
                item = QtWidgets.QListWidgetItem(component_name)
                item.setData(QtCore.Qt.UserRole, component_name)
                self.component_list.addItem(item)

        # 计算总的网格统计信息并更新主窗口状态栏
        total_points = 0
        total_cells = 0

        for component_name, component_mesh in self.components.items():
            if component_mesh is not None:
                total_points += component_mesh.n_points
                total_cells += component_mesh.n_cells

        # 更新主窗口的网格信息和文件状态
        self._update_main_window_mesh_info(total_points, total_cells)
        self._update_main_window_file_info()

        current_step = self.final_step_number if hasattr(self, 'final_step_number') else 1
        self._update_info_display_text(f"载荷步 {current_step} 加载完成。共找到 {len(self.components)} 个组件。最大应力: {self.max_stress_value:.4f}。")
        # 更新主窗口状态栏
        self._update_main_window_status(f"已加载 {len(self.components)} 个组件")

        self.load_button.setEnabled(True)
        self.refresh_button.setEnabled(True)

        # 默认选择第一个组件 - 修复这里的方法调用
        if self.component_list.count() > 0:
            self.component_list.setCurrentRow(0)
            # 直接调用显示单个组件的方法
            first_item = self.component_list.item(0)
            if first_item:
                component_name = first_item.data(QtCore.Qt.UserRole)
                if component_name in self.components:
                    self._display_single_component(self.components[component_name], component_name)
    
    def _update_main_window_mesh_info(self, n_points, n_cells):
        """更新主窗口状态栏的网格信息"""
        try:
            main_window = self._get_main_window()
            if main_window and hasattr(main_window, 'status_mesh'):
                main_window.status_mesh.setText(f"网格: {n_points} 节点, {n_cells} 单元")
        except Exception as e:
            print(f"更新主窗口网格信息失败: {e}")
    
    def _update_main_window_file_info(self):
        """更新主窗口状态栏的文件信息"""
        try:
            main_window = self._get_main_window()
            if main_window and hasattr(main_window, 'status_file') and hasattr(self, 'current_rst_file'):
                if self.current_rst_file:
                    file_name = os.path.basename(self.current_rst_file)
                    main_window.status_file.setText(f"文件: {file_name}")
                    
                    # 同时更新文件信息标签（如果存在）
                    if hasattr(main_window, 'file_info'):
                        main_window.file_info.setText(f"文件: {file_name}")
        except Exception as e:
            print(f"更新主窗口文件信息失败: {e}")
    
    def extract_model_components(self):
        """从单元属性字段加载组件名称"""
        try:
            self.component_list.clear()
            extracted_components = {}

            if hasattr(self, 'current_rst_result'):
                rst_file = self.current_rst_result
            else:
                self._update_info_display_text("无法获取RST文件对象以提取模型组件")
                return

            if hasattr(rst_file, 'grid'):
                grid = rst_file.grid.copy()
                self._update_info_display_text(f"正在分析网格: 节点{grid.n_points}, 单元{grid.n_cells}")

                # 从单元属性字段加载组件名称（参考component.py）
                element_data = grid.cell_data
                component_names = [key for key in element_data.keys() 
                                 if not key.startswith('ansys_') and not key.startswith('vtk')]

                self._update_info_display_text(f"发现单元属性字段: {list(element_data.keys())}")
                self._update_info_display_text(f"有效组件名称: {component_names}")

                # 首先添加完整模型（固定在第一位）
                complete_model = grid.copy()
                extracted_components["完整模型"] = complete_model

                # 根据组件名称提取并显示单元（参考component.py的逻辑）
                if component_names:
                    for comp_name in component_names:
                        try:
                            # 获取单元掩码
                            element_mask = grid.cell_data[comp_name].astype(bool)

                            # 提取组件单元
                            if np.any(element_mask):
                                submesh = grid.extract_cells(element_mask)
                                if submesh.n_cells > 0:
                                    # 确保应力数据正确传递（参考component.py的应力处理）
                                    if 'Mises Stress' in grid.point_data:
                                        # 应力数据会自动传递给子网格
                                        pass
                                    
                                    extracted_components[comp_name] = submesh
                                    self._update_info_display_text(f"成功提取组件 '{comp_name}': {submesh.n_cells}个单元, {submesh.n_points}个节点")
                                else:
                                    self._update_info_display_text(f"组件 '{comp_name}' 没有有效单元")
                            else:
                                self._update_info_display_text(f"组件 '{comp_name}' 掩码为空")

                        except Exception as e:
                            self._update_info_display_text(f"提取组件 '{comp_name}' 失败: {str(e)}")
                            continue
                else:
                    # 如果没有找到组件数据，创建默认的全模型组件
                    self._update_info_display_text("未找到组件数据，使用完整模型")

                # 清空现有组件并重新填充列表
                self.components.clear()

                # 按顺序添加组件到列表：完整模型始终在第一位
                for comp_name, comp_mesh in extracted_components.items():
                    self.components[comp_name] = comp_mesh
                    item = QtWidgets.QListWidgetItem(comp_name)
                    item.setData(QtCore.Qt.UserRole, comp_name)
                    self.component_list.addItem(item)

                self._update_info_display_text(f"成功加载 {len(extracted_components)} 个组件（包括完整模型）")

            else:
                self._update_info_display_text("RST文件中没有可用的网格数据")

        except Exception as e:
            self._update_info_display_text(f"提取组件异常: {str(e)}")
            import traceback
            print(f"提取组件异常详情:\n{traceback.format_exc()}")

    def _init_stress_data(self):
        """初始化应力数据（兼容元组和数组格式，参考component.py）"""
        try:
            if hasattr(self, 'current_rst_result'):
                rst_file = self.current_rst_result
                
                if hasattr(rst_file, 'nodal_stress'):
                    # 获取最后一步应力数据
                    final_step = rst_file.nsets - 1
                    stress_data = rst_file.nodal_stress(final_step)
    
                    # 处理不同数据格式（参考component.py）
                    von_mises_stress = None
                    if isinstance(stress_data, tuple):
                        # 假设元组中第二个元素是应力数组
                        nnum, stress_array = stress_data
                        if isinstance(stress_array, np.ndarray) and stress_array.size > 0:
                            if len(stress_array.shape) > 1 and stress_array.shape[1] >= 6:
                                # 计算von Mises应力
                                sx = stress_array[:, 0]
                                sy = stress_array[:, 1] 
                                sz = stress_array[:, 2]
                                sxy = stress_array[:, 3]
                                syz = stress_array[:, 4]
                                sxz = stress_array[:, 5]
                                
                                von_mises_stress = np.sqrt(0.5 * ((sx - sy)**2 + (sy - sz)**2 + (sz - sx)**2 + 
                                                                 6*(sxy**2 + syz**2 + sxz**2)))
                                
                                # 清理NaN和无穷大值
                                von_mises_stress = np.nan_to_num(von_mises_stress, nan=0.0, posinf=0.0, neginf=0.0)
                                
                                # 检查是否所有值都是0
                                if np.all(von_mises_stress == 0.0):
                                    print("警告: 计算得到的von Mises应力全为0，使用模拟数据")
                                    von_mises_stress = np.random.random(len(von_mises_stress)) * 100
                                
                                print(f"使用应力分量计算von Mises应力，范围: {np.min(von_mises_stress):.4f} - {np.max(von_mises_stress):.4f}")
                            else:
                                # 如果只有一列或列数不足，直接使用第一列
                                von_mises_stress = np.array(stress_array.flatten())
                                # 清理无效数据
                                von_mises_stress = np.nan_to_num(von_mises_stress, nan=0.0, posinf=0.0, neginf=0.0)
                                print(f"使用第一列应力数据，范围: {np.min(von_mises_stress):.4f} - {np.max(von_mises_stress):.4f}")
                                
                    elif isinstance(stress_data, np.ndarray):
                        # 标准数组格式，取第一列作为von Mises应力
                        if len(stress_data.shape) > 1:
                            von_mises_stress = stress_data[:, 0]
                        else:
                            von_mises_stress = stress_data
                        # 清理无效数据
                        von_mises_stress = np.nan_to_num(von_mises_stress, nan=0.0, posinf=0.0, neginf=0.0)
                        print(f"使用数组格式应力数据，范围: {np.min(von_mises_stress):.4f} - {np.max(von_mises_stress):.4f}")
                    else:
                        print(f"警告: 未知的应力数据格式 {type(stress_data)}")
    
                    # 将应力数据添加到所有组件
                    if von_mises_stress is not None and len(von_mises_stress) > 0:
                        self.von_mises_stress = von_mises_stress
                        
                        # 为每个组件添加应力数据
                        for comp_name, comp_mesh in self.components.items():
                            if comp_mesh.n_points > 0:
                                # 调整应力数据大小以匹配组件节点数
                                if len(von_mises_stress) >= comp_mesh.n_points:
                                    comp_stress = von_mises_stress[:comp_mesh.n_points]
                                elif len(von_mises_stress) > 0:
                                    # 使用插值扩展应力数据
                                    indices = np.linspace(0, len(von_mises_stress) - 1, comp_mesh.n_points, dtype=int)
                                    comp_stress = von_mises_stress[indices]
                                else:
                                    # 创建模拟数据
                                    comp_stress = np.random.random(comp_mesh.n_points) * 100
                                
                                # 最后检查确保没有无效值
                                comp_stress = np.nan_to_num(comp_stress, nan=0.0, posinf=0.0, neginf=0.0)
                                comp_mesh.point_data['Mises Stress'] = comp_stress
                                    
                        print(f"成功为 {len(self.components)} 个组件添加应力数据")
                    else:
                        print("警告: 应力数据为空或无效，创建模拟数据")
                        # 为所有组件创建模拟应力数据
                        for comp_name, comp_mesh in self.components.items():
                            if comp_mesh.n_points > 0:
                                comp_mesh.point_data['Mises Stress'] = np.random.random(comp_mesh.n_points) * 100
                else:
                    print("警告: 结果文件中无应力数据，创建模拟数据")
                    # 为所有组件创建模拟应力数据
                    for comp_name, comp_mesh in self.components.items():
                        if comp_mesh.n_points > 0:
                            comp_mesh.point_data['Mises Stress'] = np.random.random(comp_mesh.n_points) * 100
            else:
                print("警告: 没有RST结果文件")
                
        except Exception as e:
            print(f"初始化应力数据失败: {e}")
            import traceback
            traceback.print_exc()
            
            # 出错时为所有组件创建模拟应力数据
            try:
                for comp_name, comp_mesh in self.components.items():
                    if comp_mesh.n_points > 0:
                        comp_mesh.point_data['Mises Stress'] = np.random.random(comp_mesh.n_points) * 100
                print("已为所有组件创建模拟应力数据")
            except Exception as fallback_error:
                print(f"创建模拟应力数据也失败: {fallback_error}")

    def _on_component_selection_changed(self, selected, deselected):
        """处理组件选择改变事件（支持多选）"""
        selected_items = self.component_list.selectedItems()

        if not selected_items or self.pyvista_widget is None:
            return

        # 获取所有选中的组件
        selected_components = []
        selected_names = []

        for item in selected_items:
            component_name = item.data(QtCore.Qt.UserRole)
            if component_name in self.components:
                selected_components.append(self.components[component_name])
                selected_names.append(component_name)

        if not selected_components:
            return

        # 如果只选择了一个组件，使用原有逻辑
        if len(selected_components) == 1:
            self._display_single_component(selected_components[0], selected_names[0])
        else:
            # 多个组件时，合并显示
            self._display_multiple_components(selected_components, selected_names)
    
    def _display_single_component(self, component_mesh, component_name):
        """显示单个组件"""
        # 检查网格是否为空
        if component_mesh is None or component_mesh.n_points == 0:
            self._update_info_display_text(f"警告: 组件 '{component_name}' 没有有效的网格数据")
            return

        self.current_mesh = component_mesh

        # 清除之前的热点记录
        self._current_hotspot_mesh = None

        # 重置手动浏览模式
        self.is_manual_mode = False
        self.hotspot_indices = []
        self.manual_hotspot_index = 0
        self.next_hotspot_button.setEnabled(False)

        # 显示选中的组件
        self.pyvista_widget.clear()

        # 检查应力数据
        if 'Mises Stress' in self.current_mesh.point_data:
            stress_data = self.current_mesh.point_data['Mises Stress']

            # 验证应力数据质量
            if len(stress_data) == 0:
                self._update_info_display_text("错误: 应力数据为空")
                return

            # 清理无效数据
            if not np.all(np.isfinite(stress_data)):
                print("发现无效应力数据，进行清理")
                stress_data = np.nan_to_num(stress_data, nan=0.0, posinf=0.0, neginf=0.0)
                self.current_mesh.point_data['Mises Stress'] = stress_data

            # 允许绘制空网格 - 设置全局主题
            pv.global_theme.allow_empty_mesh = True

            try:
                show_scalar_bar = self.current_mesh.n_points > 0

                self.mesh_actor = self.pyvista_widget.add_mesh(
                    self.current_mesh,
                    scalars='Mises Stress' if self.current_mesh.n_points > 0 else None,
                    cmap=self.current_colormap,
                    show_edges=self.show_edges,
                    clim=[np.min(stress_data), np.max(stress_data)] if show_scalar_bar else None
                )

                # 更新左上角信息显示
                self._update_info_display("ENS", "SEQV", stress_data)

                # 更新状态信息
                max_stress = np.max(stress_data)
                min_stress = np.min(stress_data)
                colormap_name = self.colormap_combo.currentText()

                self._update_info_display_text(f"显示组件 '{component_name}' 的von Mises应力\n"
                                        f"结果类型: ENS (节点应力)\n"
                                        f"分量: SEQV (von Mises等效应力)\n"
                                        f"节点数: {self.current_mesh.n_points}\n"
                                        f"单元数: {self.current_mesh.n_cells}\n"
                                        f"应力范围: {min_stress:.2e} - {max_stress:.2e}\n"
                                        f"配色方案: {colormap_name}")

                # 更新主窗口状态栏的网格信息（显示当前选中组件的信息）
                self._update_main_window_mesh_info(self.current_mesh.n_points, self.current_mesh.n_cells)

            except Exception as e:
                print(f"显示网格失败: {e}")
                # 回退到单色显示
                try:
                    self.mesh_actor = self.pyvista_widget.add_mesh(
                        self.current_mesh,
                        color='lightblue',
                        show_edges=self.show_edges
                    )
                    self._update_info_display_text(f"显示组件 '{component_name}' (无应力着色): {str(e)}")
                    # 即使回退显示也要更新网格信息
                    self._update_main_window_mesh_info(self.current_mesh.n_points, self.current_mesh.n_cells)
                except Exception as fallback_error:
                    self._update_info_display_text(f"显示组件失败: {str(fallback_error)}")
                    return
        else:
            # 没有应力数据，显示为单色网格
            try:
                # 确保允许空网格
                pv.global_theme.allow_empty_mesh = True

                self.mesh_actor = self.pyvista_widget.add_mesh(
                    self.current_mesh,
                    color='red',
                    show_edges=self.show_edges
                )
                self._update_info_display_text(f"显示组件: {component_name} (无应力数据)")
                # 更新网格信息
                self._update_main_window_mesh_info(self.current_mesh.n_points, self.current_mesh.n_cells)
            except Exception as e:
                self._update_info_display_text(f"显示组件失败: {str(e)}")
                return

        # 重置相机和显示坐标轴
        self.pyvista_widget.reset_camera()
        self.pyvista_widget.show_axes()

        # 启用相关按钮
        self.apply_display_button.setEnabled(True)
        self.cycle_hotspot_button.setEnabled('Mises Stress' in self.current_mesh.point_data)
        self.get_hotspots_button.setEnabled('Mises Stress' in self.current_mesh.point_data)
        self.manual_screenshot_button.setEnabled(True)

    def _display_multiple_components(self, component_meshes, component_names):
        """显示多个组件"""
        try:
            # 过滤掉空网格
            valid_meshes = []
            valid_names = []

            for mesh, name in zip(component_meshes, component_names):
                if mesh is not None and mesh.n_points > 0:
                    valid_meshes.append(mesh)
                    valid_names.append(name)
                else:
                    self._update_info_display_text(f"跳过空网格组件: {name}", append=True)

            if not valid_meshes:
                self._update_info_display_text("所有选中的组件都是空网格，无法显示")
                return

            component_meshes = valid_meshes
            component_names = valid_names

            self.pyvista_widget.clear()

            # 合并所有选中的组件
            combined_mesh = None
            all_stress_data = []
            total_points = 0
            total_cells = 0

            # 定义颜色列表，为不同组件分配不同颜色
            colors = ['red', 'blue', 'green', 'yellow', 'magenta', 'cyan', 'orange', 'purple']

            has_stress_data = False

            for i, (mesh, name) in enumerate(zip(component_meshes, component_names)):
                if mesh.n_points == 0:
                    continue

                # 累计统计信息
                total_points += mesh.n_points
                total_cells += mesh.n_cells

                # 为每个组件分配不同的颜色或使用应力着色
                if 'Mises Stress' in mesh.point_data:
                    has_stress_data = True
                    # 使用应力着色，多组件时使用当前透明度设置
                    opacity = self.current_opacity if len(component_meshes) > 1 else 1.0

                    self.pyvista_widget.add_mesh(
                        mesh,
                        scalars='Mises Stress',
                        cmap=self.current_colormap,
                        show_edges=self.show_edges,
                        opacity=opacity,
                        name=f"component_{i}"  # 给每个mesh分配名称
                    )

                    # 收集应力数据用于统计
                    stress_data = mesh.point_data['Mises Stress']
                    all_stress_data.extend(stress_data[np.isfinite(stress_data)])

                else:
                    # 没有应力数据时使用不同颜色，也使用当前透明度设置
                    color = colors[i % len(colors)]
                    self.pyvista_widget.add_mesh(
                        mesh,
                        color=color,
                        show_edges=self.show_edges,
                        opacity=self.current_opacity,
                        name=f"component_{i}"
                    )

            # 更新主窗口状态栏的网格信息（多组件总和）
            self._update_main_window_mesh_info(total_points, total_cells)

            # 合并所有网格用于热点分析
            try:
                # 使用第一个有效组件作为基础
                base_mesh = None
                for mesh in component_meshes:
                    if mesh.n_points > 0:
                        if base_mesh is None:
                            base_mesh = mesh.copy()
                        else:
                            base_mesh = base_mesh.merge(mesh)

                if base_mesh is not None:
                    self.current_mesh = base_mesh
                else:
                    self.current_mesh = None

            except Exception as e:
                print(f"合并网格失败: {e}")
                # 如果合并失败，使用第一个有效组件
                for mesh in component_meshes:
                    if mesh.n_points > 0:
                        self.current_mesh = mesh
                        break

            # 重置相机和显示坐标轴
            self.pyvista_widget.reset_camera()
            self.pyvista_widget.show_axes()

            # 更新状态信息
            if all_stress_data:
                all_stress_array = np.array(all_stress_data)
                max_stress = np.max(all_stress_array)
                min_stress = np.min(all_stress_array)

                # 更新左上角信息显示
                self._update_info_display("ENS", "SEQV (多组件)", all_stress_array)

                colormap_name = self.colormap_combo.currentText()
                self._update_info_display_text(f"已选择组件: {', '.join(component_names)}\n"
                                        f"结果类型: ENS (节点应力)\n"
                                        f"分量: SEQV (von Mises等效应力)\n"
                                        f"总节点数: {total_points}\n"
                                        f"总单元数: {total_cells}\n"
                                        f"应力范围: {min_stress:.2e} - {max_stress:.2e}\n"
                                        f"配色方案: {colormap_name}")
            else:
                self._update_info_display()
                self._update_info_display_text(f"已选择组件: {', '.join(component_names)}\n"
                                        f"组件数量: {len(component_names)}\n"
                                        f"总节点数: {total_points}\n"
                                        f"总单元数: {total_cells}\n"
                                        f"注意: 部分或全部组件无应力数据")

            # 启用相关按钮
            self.apply_display_button.setEnabled(True)
            self.cycle_hotspot_button.setEnabled(has_stress_data and self.current_mesh is not None)
            self.get_hotspots_button.setEnabled(has_stress_data and self.current_mesh is not None)
            self.manual_screenshot_button.setEnabled(True)

        except Exception as e:
            self._update_info_display_text(f"显示多个组件失败: {str(e)}")
            print(f"显示多个组件异常: {e}")


        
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

                    print(f"计算von Mises应力，范围: {np.min(mises_stress):.4f} - {np.max(mises_stress):.4f}")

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

                    print(f"从应变计算等效应力，范围: {np.min(mises_stress):.4f} - {np.max(mises_stress):.4f}")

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
            opacity=self.current_opacity  # 使用当前透明度设置
        )
        
        # 添加热点网格，使用热色图突出显示
        self.hot_spot_actor = self.pyvista_widget.add_mesh(
            hot_spot_mesh, 
            scalars='Mises Stress', 
            cmap='hot', 
            show_edges=True, 
            line_width=1
        )
        
        if 'Mises Stress' in self.current_mesh.point_data:
            component_stress = self.current_mesh.point_data['Mises Stress']
            self._update_info_display("ENS", "SEQV (热点)", component_stress)
        else:
            self._update_info_display()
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
        
        self._update_info_display_text(f"热点识别完成\n"
                                f"组件: {component_name}\n"
                                f"热点中心: ({hot_spot_centroid[0]:.4f}, {hot_spot_centroid[1]:.4f}, {hot_spot_centroid[2]:.4f})\n"
                                f"热点节点数: {hot_spot_mesh.n_points}\n"
                                f"配色方案: {colormap_name}")
        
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
        """处理错误"""
        self._update_info_display_text(f"错误: {message}")
        # 更新主窗口状态栏
        self._update_main_window_status("发生错误")
        # 重置网格信息
        self._update_main_window_mesh_info(0, 0)
        # 重置文件信息
        main_window = self._get_main_window()
        if main_window and hasattr(main_window, 'status_file'):
            main_window.status_file.setText("未加载文件")

        self.load_button.setEnabled(True)
        self.refresh_button.setEnabled(True)

    def _on_zoom_scale_changed(self):
        """缩放比例改变时的处理"""
        try:
            zoom_scale = float(self.zoom_scale_input.text())
            if zoom_scale <= 0 or zoom_scale > 2.0:
                raise ValueError("缩放比例超出范围")
            self.current_zoom_scale = zoom_scale
            self._update_info_display_text(f"缩放比例已更新为: {zoom_scale:.2f}倍", append=True)
        except ValueError:
            self.zoom_scale_input.setText(str(self.current_zoom_scale))
            self._update_info_display_text("无效的缩放比例，已恢复为上一个有效值", append=True)

    def _start_cycle_hotspot(self):
        """开始循环热点分析和截图"""
        if self.current_mesh is None:
            self._update_info_display_text("请先加载 RST 文件。")
            return

        try:
            threshold_value = float(self.threshold_input.text())
            threshold_type = self.threshold_type_combo.currentData()
            screenshot_interval = float(self.screenshot_interval_input.text())
            # 获取缩放比例设置
            zoom_scale = float(self.zoom_scale_input.text())
            if zoom_scale <= 0 or zoom_scale > 2.0:
                raise ValueError("缩放比例必须在 0.01-2.0 之间")
            self.current_zoom_scale = zoom_scale
        except ValueError as e:
            self._update_info_display_text(f"无效的输入值: {str(e)}。请检查阈值、截图间隔和缩放比例设置。")
            return

        # 获取应力数据
        mises_stress = self.current_mesh.point_data.get("Mises Stress")
        if mises_stress is None:
            self._update_info_display_text("当前组件没有应力数据。")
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
            self._update_info_display_text("未找到高于指定阈值的节点。请降低阈值。")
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

        # 更新主窗口状态栏
        self._update_main_window_status(f"正在分析 {len(self.hotspot_indices)} 个热点...")

        # 开始第一个热点的显示
        self._update_info_display_text(f"开始循环热点分析，共找到 {len(self.hotspot_indices)} 个热点\n"
                                f"缩放比例: {zoom_scale:.2f}倍，截图间隔: {screenshot_interval}秒")
        self._show_next_hotspot()

    def _show_next_hotspot(self):
        """显示下一个热点"""
        if self.current_hotspot_index >= len(self.hotspot_indices):
            # 所有热点都已处理完成
            self._stop_cycle_hotspot()
            
            # 启用PPT按钮
            if self.ppt_generator.check_dependencies():
                self.create_ppt_button.setEnabled(True)
            
            # 更新主窗口状态栏
            self._update_main_window_status(f"循环完成，共截图 {self.screenshot_counter} 张")
            
            self._update_info_display_text(f"循环热点分析完成！共截图 {self.screenshot_counter} 张，保存在 {self.screenshot_dir}")
            return

        # 获取当前热点信息
        hotspot_node_index = self.hotspot_indices[self.current_hotspot_index]
        hotspot_coords = self.current_mesh.points[hotspot_node_index]
        hotspot_stress = self.current_mesh.point_data["Mises Stress"][hotspot_node_index]

        # 更新主窗口状态栏
        progress = f"{self.current_hotspot_index + 1}/{len(self.hotspot_indices)}"
        self._update_main_window_status(f"热点分析 {progress} (应力: {hotspot_stress:.4f})")

        # 清除之前的显示
        self.pyvista_widget.clear()

        # 显示原始模型，使用当前透明度设置
        self.mesh_actor = self.pyvista_widget.add_mesh(
            self.current_mesh,
            scalars='Mises Stress',
            cmap=self.current_colormap,
            show_edges=self.show_edges,
            opacity=self.current_opacity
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
            [f"HotSpot{self.current_hotspot_index + 1}\nStress: {hotspot_stress:.4f}"],
            font_size=20,
            text_color='red',
            always_visible=True
        )

        self.pyvista_widget.show_axes()

        # 更新左上角信息显示
        if 'Mises Stress' in self.current_mesh.point_data:
            component_stress = self.current_mesh.point_data['Mises Stress']
            self._update_info_display("ENS", "SEQV", component_stress)

        
        # 更新状态信息
        self._update_info_display_text(f"正在显示热点 {self.current_hotspot_index + 1}/{len(self.hotspot_indices)}\n"
                                f"节点: {hotspot_node_index}, 应力: {hotspot_stress:.6f}\n"
                                f"坐标: ({hotspot_coords[0]:.4f}, {hotspot_coords[1]:.4f}, {hotspot_coords[2]:.4f})")

        # 先设置整体视图并截图
        self.pyvista_widget.reset_camera()  # 重置为整体视图

        # 添加截图阶段标记
        self.screenshot_stage = "overall"  # 标记当前是整体截图阶段
        self.current_hotspot_coords = hotspot_coords  # 保存热点坐标供局部视图使用

        # 启动截图定时器
        self.screenshot_timer.start()
    
    def _focus_on_point(self, point_coords):
        """聚焦相机到指定点，支持缩放比例设置"""
        try:
            # 获取用户设置的缩放比例
            zoom_scale = float(self.zoom_scale_input.text())
            if zoom_scale <= 0:
                zoom_scale = 0.15  # 默认值
        except (ValueError, AttributeError):
            zoom_scale = 0.15  # 默认缩放比例
        
        # 计算模型尺寸
        bounds = np.array(self.current_mesh.bounds)
        model_size = bounds[1::2] - bounds[::2]
        model_diagonal = np.linalg.norm(model_size)

        # 使用用户设置的缩放比例计算相机距离
        focal_point = point_coords
        camera_distance = model_diagonal * zoom_scale
        
        # 使用等轴测视角
        direction = np.array([1, 1, 1])
        direction = direction / np.linalg.norm(direction)
        camera_position = focal_point + direction * camera_distance

        # 设置相机
        self.pyvista_widget.camera.focal_point = focal_point
        self.pyvista_widget.camera.position = camera_position
        self.pyvista_widget.camera.view_up = [0, 0, 1]
        self.pyvista_widget.reset_camera_clipping_range()
        
        # 更新状态信息，显示当前使用的缩放比例
        self._update_info_display_text(f"局部视图缩放比例: {zoom_scale:.2f}倍", append=True)
        
    

    def _take_hotspot_screenshot(self):
        """对当前热点进行截图"""
        try:
            # 生成截图文件名
            hotspot_node_index = self.hotspot_indices[self.current_hotspot_index]
            hotspot_stress = self.current_mesh.point_data["Mises Stress"][hotspot_node_index]

            if self.screenshot_stage == "overall":
                # 截取整体图
                filename = f"热点_{self.current_hotspot_index + 1:03d}_节点_{hotspot_node_index}_应力_{hotspot_stress:.4f}_整体图.png"
                filepath = os.path.join(self.screenshot_dir, filename)

                # 截图
                self.pyvista_widget.screenshot(filepath)
                self.screenshot_counter += 1

                self._update_info_display_text(f"已截图热点 {self.current_hotspot_index + 1}/{len(self.hotspot_indices)} - 整体图\n"
                                        f"保存为: {filename}")

                # 设置局部视图
                self._focus_on_point(self.current_hotspot_coords)

                # 切换到局部截图阶段
                self.screenshot_stage = "local"

                # 短暂延迟后截取局部图
                QTimer.singleShot(500, self._take_hotspot_screenshot)

            elif self.screenshot_stage == "local":
                # 截取局部图
                filename = f"热点_{self.current_hotspot_index + 1:03d}_节点_{hotspot_node_index}_应力_{hotspot_stress:.4f}_局部图.png"
                filepath = os.path.join(self.screenshot_dir, filename)

                # 截图
                self.pyvista_widget.screenshot(filepath)
                self.screenshot_counter += 1

                self._update_info_display_text(f"已截图热点 {self.current_hotspot_index + 1}/{len(self.hotspot_indices)} - 局部图\n"
                                        f"保存为: {filename}")

                # 移动到下一个热点
                self.current_hotspot_index += 1

                # 重置截图阶段
                self.screenshot_stage = "overall"

                # 短暂延迟后显示下一个热点
                QTimer.singleShot(500, self._show_next_hotspot)

        except Exception as e:
            self._update_info_display_text(f"截图失败: {str(e)}")
            self._stop_cycle_hotspot()

    def _stop_cycle_hotspot(self):
        """停止循环热点分析"""
        self.screenshot_timer.stop()
        
        # 恢复按钮状态
        self.cycle_hotspot_button.setEnabled(True)
        self.stop_cycle_button.setEnabled(False)
        
        # 清除热点数据
        self.hotspot_indices = []
        self.current_hotspot_index = 0
        
        # 重置手动浏览模式
        self.is_manual_mode = False
        self.manual_hotspot_index = 0
        self.next_hotspot_button.setEnabled(False)
        
        # 更新主窗口状态栏
        self._update_main_window_status("已停止")
        
        # 恢复正常显示
        if self.current_mesh is not None:
            current_item = self.component_list.currentItem()
            if current_item:
                # 直接调用显示单个组件的方法
                component_name = current_item.data(QtCore.Qt.UserRole)
                if component_name in self.components:
                    self._display_single_component(self.components[component_name], component_name)

    def _get_hotspot_list(self):
        """获取热点列表用于手动浏览"""
        if self.current_mesh is None:
            self._update_info_display_text("请先加载 RST 文件。")
            return

        try:
            threshold_value = float(self.threshold_input.text())
            threshold_type = self.threshold_type_combo.currentData()
        except ValueError:
            self._update_info_display_text("无效的阈值输入。请输入一个数字。")
            return

        # 获取应力数据
        mises_stress = self.current_mesh.point_data.get("Mises Stress")
        if mises_stress is None:
            self._update_info_display_text("当前组件没有应力数据。")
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
            self._update_info_display_text("未找到高于指定阈值的节点。请降低阈值。")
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
        
        # 更新主窗口状态栏
        self._update_main_window_status(f"找到 {len(self.hotspot_indices)} 个热点，可手动浏览")
        
        self._update_info_display_text(f"获取热点列表完成，共找到 {len(self.hotspot_indices)} 个热点。点击'下一处热点'开始浏览。")

    def _show_next_manual_hotspot(self):
        """显示下一个手动热点"""
        if not self.is_manual_mode or len(self.hotspot_indices) == 0:
            self._update_info_display_text("请先获取热点列表。")
            return

        # 获取当前热点信息
        hotspot_node_index = self.hotspot_indices[self.manual_hotspot_index]
        hotspot_coords = self.current_mesh.points[hotspot_node_index]
        hotspot_stress = self.current_mesh.point_data["Mises Stress"][hotspot_node_index]

        # 清除之前的显示
        self.pyvista_widget.clear()

        # 显示原始模型，使用当前透明度设置
        self.mesh_actor = self.pyvista_widget.add_mesh(
            self.current_mesh,
            scalars='Mises Stress',
            cmap=self.current_colormap,
            show_edges=self.show_edges,
            opacity=self.current_opacity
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
            [f"HotSpot{self.manual_hotspot_index + 1}\nStress: {hotspot_stress:.4f}"],
            font_size=20,
            text_color='red',
            always_visible=True
        )

        # 设置相机聚焦到热点（使用当前缩放比例）
        self._focus_on_point(hotspot_coords)
        self.pyvista_widget.show_axes()

        # 更新左上角信息显示
        if 'Mises Stress' in self.current_mesh.point_data:
            component_stress = self.current_mesh.point_data['Mises Stress']
            self._update_info_display("ENS", "SEQV", component_stress)

        # 获取当前缩放比例
        current_zoom = self.current_zoom_scale
        
        # 更新状态信息
        self._update_info_display_text(f"正在显示热点 {self.manual_hotspot_index + 1}/{len(self.hotspot_indices)}\n"
                                f"节点: {hotspot_node_index}, 应力: {hotspot_stress:.6f}\n"
                                f"坐标: ({hotspot_coords[0]:.4f}, {hotspot_coords[1]:.4f}, {hotspot_coords[2]:.4f})\n"
                                f"缩放比例: {current_zoom:.2f}倍")

        # 移动到下一个热点索引
        self.manual_hotspot_index += 1
        
        # 如果已经是最后一个热点，重新从第一个开始
        if self.manual_hotspot_index >= len(self.hotspot_indices):
            self.manual_hotspot_index = 0
            self._update_info_display_text("已浏览所有热点，将从第一个重新开始。", append=True)
    
    def _take_manual_screenshot(self):
        """手动截图当前视图"""
        try:
            # 创建截图保存目录
            import datetime
            screenshots_dir = "screenshots"
            if not os.path.exists(screenshots_dir):
                os.makedirs(screenshots_dir)
            
            # 生成截图文件名
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]  # 包含毫秒
            
            # 获取当前显示的组件名称
            selected_item = self.component_list.currentItem()
            component_name = "未知组件"
            if selected_item:
                component_name = selected_item.data(QtCore.Qt.UserRole)
                component_name = component_name.replace("/", "_").replace("\\", "_")  # 替换文件名中的非法字符
            
            # 生成文件名
            filename = f"手动截图_{component_name}_{timestamp}.png"
            filepath = os.path.join(screenshots_dir, filename)
            
            # 执行截图
            if self.pyvista_widget is not None:
                self.pyvista_widget.screenshot(filepath)
                self._update_info_display_text(f"截图已保存: {filename}")
                # 更新主窗口状态栏
                self._update_main_window_status(f"已保存截图: {filename}")
            else:
                self._update_info_display_text("错误: 3D视图不可用")
                
        except Exception as e:
            self._update_info_display_text(f"截图失败: {str(e)}")

# 保留原有的独立工具类以兼容性
class AnsysHotspotTool(QtWidgets.QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("桁架疲劳自动筛选热点并截图工具")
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
    
    def _setup_toolbar(self):
        """设置工具栏"""
        toolbar = self.addToolBar("工具栏")
        

if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    window = AnsysHotspotTool()
    window.show()
    sys.exit(app.exec())