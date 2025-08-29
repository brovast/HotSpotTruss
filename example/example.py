# -*- coding: utf-8 -*-
# @Time    : 2025/04/29 12:00
# @Author  : xmh
# @File    : ansys_viewer.py
# @Software: VSCode
# @Description: 桁架自动筛选热点并截图工具
# @Version : 1.0
# @打包命令：pyinstaller --icon=truss_icon.ico --add-binary "envs\pyansys\Lib\site-packages\vtk.libs\*.dll;." --hidden-import=vtkmodules.all --hidden-import=vtk .\01-Cabin_hood_automatic_hotspot_screenshot_tool.py
# @带图标打包：pyinstaller --icon=truss_icon.ico --add-binary "envs\pyansys\Lib\site-packages\vtk.libs\*.dll;." --hidden-import=vtkmodules.all --hidden-import=vtk .\01-Cabin_hood_automatic_hotspot_screenshot_tool.py
#pyinstaller -F -w -i logo.ico --splash splash.png --add-binary "D:\IndSoftware\miniforge3\envs\pyansys\Lib\site-packages\vtk.libs\*.dll;." --hidden-import=vtkmodules.all --hidden-import=vtk .\01-Cabin_hood_automatic_hotspot_screenshot_tool.py
import sys
import os
import traceback
import json
import datetime
from pathlib import Path
from ansys.mapdl import reader as pymapdl_reader
import pyvista as pv
import numpy as np
from PySide6.QtWidgets import (QApplication, QMainWindow, QVBoxLayout, QHBoxLayout, 
                              QWidget, QPushButton, QComboBox, QFileDialog, QLabel, 
                              QGroupBox, QMessageBox, QTextEdit, QSplitter, QStatusBar,
                              QToolBar, QDockWidget, QDialog, QLineEdit, QFormLayout,
                              QDialogButtonBox, QCheckBox, QListWidget, QAbstractItemView,
                              QTabWidget, QSplashScreen, QSpinBox)
from PySide6.QtCore import Qt, QSize, Signal, QObject
from PySide6.QtGui import QIcon, QColor, QFont, QPalette, QPixmap, QBrush ,QAction
from pyvistaqt import QtInteractor
import vtkmodules.all as vtk
import time

# 设置pyvista主题以获得更好的显示效果
pv.set_plot_theme("document")
pv.global_theme.background = 'white'  # 设置背景为白色

class AllowableValueDialog(QDialog):
    """应变许用值设置对话框"""
    def __init__(self, parent=None, current_value=None):
        super().__init__(parent)
        self.setWindowTitle("设置应变许用值")
        self.resize(300, 100)
        
        layout = QFormLayout(self)
        
        # 应变许用值输入框
        self.value_edit = QLineEdit()
        if current_value is not None:
            self.value_edit.setText(str(current_value))
        layout.addRow("应变许用值:", self.value_edit)
        
        # 按钮
        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)
        
    def get_value(self):
        """获取输入的许用值"""
        try:
            return float(self.value_edit.text())
        except ValueError:
            return None

class AnsysViewer(QMainWindow):
    def __init__(self):
        super().__init__()
        self.rst_file = None
        self.current_result_set = 0
        # 设置窗口图标
        icon_path = "D:\\XMH_PROJECT\\Python\\pyansys\\logo.ico"
        self.setWindowIcon(QIcon(icon_path))
        # 添加新属性
        self.allowable_strain = None  # 应变许用值
        self.components = []  # 模型中的组件列表
        self.selected_components = []  # 选中的组件
        self.config_file = "ansys_viewer_config.json"  # 配置文件
        self.screenshots_dir = "screenshots"  # 截图保存目录
        self.hot_spot_threshold = 0.9  # 热点阈值（相对于许用值的比例）
        self.info_text_actor = None  # 左上角信息显示actor
        
        # 先初始化UI，创建debug_text
        self.setup_ui()
        
        # 然后再加载配置
        self.load_config()
        
    def setup_ui(self):
        self.setWindowTitle("桁架自动筛选热点并截图工具")
        self.resize(1200, 800)
        
        # 创建工具栏
        self.setup_toolbar()
        
        # 创建状态栏
        self.statusBar = QStatusBar()
        self.setStatusBar(self.statusBar)
        self.statusBar.showMessage("准备就绪")
        
        # 创建中央部件 - 使用QSplitter分割左右两部分
        central_widget = QSplitter(Qt.Horizontal)
        self.setCentralWidget(central_widget)
        
        # 左侧面板 - 功能区
        self.left_panel = QWidget()
        left_layout = QVBoxLayout(self.left_panel)
        left_layout.setContentsMargins(5, 5, 5, 5)
        
        # 文件信息标签
        self.info_label = QLabel("RST文件信息")
        self.info_label.setWordWrap(True)
        self.info_label.setAlignment(Qt.AlignTop)
        left_layout.addWidget(self.info_label)
        
        # 结果类型选择
        self.result_type_box = QGroupBox("结果类型")
        result_type_layout = QVBoxLayout()
        self.result_type_box.setLayout(result_type_layout)
        
        self.result_combo = QComboBox()
        self.result_combo.currentIndexChanged.connect(self.on_result_type_changed)
        result_type_layout.addWidget(self.result_combo)
        
        left_layout.addWidget(self.result_type_box)
        
        # 结果集选择
        self.result_set_box = QGroupBox("结果集")
        result_set_layout = QVBoxLayout()
        self.result_set_box.setLayout(result_set_layout)
        
        self.result_set_combo = QComboBox()
        self.result_set_combo.currentIndexChanged.connect(self.update_result_set)
        result_set_layout.addWidget(self.result_set_combo)
        
        left_layout.addWidget(self.result_set_box)
        
        # 分量选择
        self.component_box = QGroupBox("分量")
        component_layout = QVBoxLayout()
        self.component_box.setLayout(component_layout)
        
        self.component_combo = QComboBox()
        self.component_combo.currentIndexChanged.connect(self.update_visualization)
        component_layout.addWidget(self.component_combo)
        
        left_layout.addWidget(self.component_box)
        
        # 新增：模型组件列表
        self.components_box = QGroupBox("模型组件")
        components_layout = QVBoxLayout()
        self.components_box.setLayout(components_layout)
        
        self.components_list = QListWidget()
        self.components_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.components_list.itemSelectionChanged.connect(self.on_component_selection_changed)
        components_layout.addWidget(self.components_list)
        
        left_layout.addWidget(self.components_box)
        
        # 显示设置组
        display_box = QGroupBox("显示设置")
        display_layout = QVBoxLayout()
        display_box.setLayout(display_layout)
        
        # 显示边缘选项
        self.show_edges_btn = QPushButton("显示/隐藏边缘")
        self.show_edges_btn.setCheckable(True)
        self.show_edges_btn.setChecked(True)
        self.show_edges_btn.clicked.connect(self.toggle_edges)
        display_layout.addWidget(self.show_edges_btn)
        
        # 显示坐标轴选项
        self.show_axes_btn = QPushButton("显示/隐藏坐标轴")
        self.show_axes_btn.setCheckable(True)
        self.show_axes_btn.setChecked(True)
        self.show_axes_btn.clicked.connect(self.toggle_axes)
        display_layout.addWidget(self.show_axes_btn)
        
        left_layout.addWidget(display_box)
        
        # 底部填充物，使控件不被拉长
        left_layout.addStretch()
        
        # 右侧面板 - 显示区
        self.right_panel = QWidget()
        right_layout = QVBoxLayout(self.right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建PyVista Qt交互器
        self.plotter = QtInteractor()
        right_layout.addWidget(self.plotter)
        
        # 添加左右两个面板到分割器
        central_widget.addWidget(self.left_panel)
        central_widget.addWidget(self.right_panel)
        
        # 设置分割比例
        central_widget.setSizes([300, 900])  # 左右比例约为1:3
        
        # 创建底部停靠窗口用于调试信息
        self.debug_dock = QDockWidget("调试信息", self)
        self.debug_dock.setAllowedAreas(Qt.BottomDockWidgetArea)
        self.debug_text = QTextEdit()
        self.debug_text.setReadOnly(True)
        self.debug_dock.setWidget(self.debug_text)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.debug_dock)
        self.debug_dock.setVisible(False)  # 默认隐藏
        
        # 初始禁用部分控件
        self.result_type_box.setEnabled(False)
        self.result_set_box.setEnabled(False)
        self.component_box.setEnabled(False)
        self.components_box.setEnabled(False)
        self.show_edges_btn.setEnabled(False)
        self.show_axes_btn.setEnabled(False)
        
    def setup_toolbar(self):
        # 创建工具栏
        self.toolbar = QToolBar("主工具栏")
        self.toolbar.setIconSize(QSize(32, 32))
        self.addToolBar(self.toolbar)
        
        # 加载文件操作
        self.load_action = QAction("导入", self)
        self.load_action.setStatusTip("加载Ansys结果文件")
        self.load_action.triggered.connect(self.load_rst_file)
        self.toolbar.addAction(self.load_action)
        
        self.toolbar.addSeparator()
        
        # 许用应变设置
        self.set_allowable_action = QAction("设置许用应变", self)
        self.set_allowable_action.setStatusTip("设置应变许用值")
        self.set_allowable_action.triggered.connect(self.set_allowable_value)
        self.toolbar.addAction(self.set_allowable_action)
        self.toolbar.addSeparator()
        
        # 重置视图操作
        self.reset_view_action = QAction("重置视图", self)
        self.reset_view_action.setStatusTip("重置3D视图")
        self.reset_view_action.triggered.connect(self.reset_view)
        self.reset_view_action.setEnabled(False)
        self.toolbar.addAction(self.reset_view_action)
        
        # 截图操作
        self.screenshot_action = QAction("截图", self)
        self.screenshot_action.setStatusTip("保存当前视图截图")
        self.screenshot_action.triggered.connect(self.take_screenshot)
        self.screenshot_action.setEnabled(False)
        self.toolbar.addAction(self.screenshot_action)
        
        # 自动分析热点
        self.analyze_hotspots_action = QAction("分析热点", self)
        self.analyze_hotspots_action.setStatusTip("自动分析并截取热点区域")
        self.analyze_hotspots_action.triggered.connect(self.analyze_hotspots)
        self.analyze_hotspots_action.setEnabled(False)
        self.toolbar.addAction(self.analyze_hotspots_action)
        
        # 智能视角选项
        self.smart_view_action = QAction("智能视角", self)
        self.smart_view_action.setStatusTip("在热点分析时自动选择最佳视角")
        self.smart_view_action.setCheckable(True)
        self.smart_view_action.setChecked(True)  # 默认启用
        self.toolbar.addAction(self.smart_view_action)
        
        # 相机旋转控制
        self.toolbar.addSeparator()
        
        # 旋转轴选择
        rotation_label = QLabel("旋转轴:")
        self.toolbar.addWidget(rotation_label)
        
        self.rotation_axis_combo = QComboBox()
        self.rotation_axis_combo.addItems(["无旋转", "X轴", "Y轴", "Z轴"])
        self.rotation_axis_combo.setCurrentText("无旋转")
        self.rotation_axis_combo.setToolTip("选择相机视角的旋转轴")
        self.toolbar.addWidget(self.rotation_axis_combo)
        
        # 旋转角度设置
        angle_label = QLabel("角度:")
        self.toolbar.addWidget(angle_label)
        
        self.rotation_angle_spin = QSpinBox()
        self.rotation_angle_spin.setRange(-360, 360)
        self.rotation_angle_spin.setValue(90)
        self.rotation_angle_spin.setSuffix("°")
        self.rotation_angle_spin.setToolTip("设置旋转角度（度）")
        self.toolbar.addWidget(self.rotation_angle_spin)
        
        # 新增：更新视图按钮
        self.update_view_btn = QPushButton("更新视角")
        self.update_view_btn.setToolTip("根据当前旋转设置更新视角")
        self.update_view_btn.clicked.connect(self.update_camera_view)
        self.update_view_btn.setEnabled(False)  # 初始状态禁用，加载文件后启用
        self.toolbar.addWidget(self.update_view_btn)
        
        self.toolbar.addSeparator()
        
        # 调试信息操作
        self.debug_action = QAction("调试信息", self)
        self.debug_action.setStatusTip("显示/隐藏调试信息")
        self.debug_action.setCheckable(True)
        self.debug_action.triggered.connect(self.toggle_debug_info)
        self.toolbar.addAction(self.debug_action)
    
    def reset_view(self):
        """重置3D视图"""
        if self.plotter:
            self.plotter.reset_camera()
            self.log_debug("重置视图")
            
    def take_screenshot(self, file_path=None, add_hotspot_marker=False, hotspot_coords=None):
        """保存当前视图截图"""
        if self.rst_file is None:
            return
            
        if file_path is None:
            file_path, _ = QFileDialog.getSaveFileName(
                self, "保存截图", "", "PNG图片 (*.png);;JPEG图片 (*.jpg);;所有文件 (*.*)"
            )
        
        if file_path:
            # 如果需要添加热点标记
            marker_actor = None
            if add_hotspot_marker and hotspot_coords is not None:
                marker_actor = self.add_hotspot_marker(hotspot_coords)
            
            # 设置背景为白色（如果尚未设置）
            original_color = self.plotter.background_color
            if not np.array_equal(original_color, [1, 1, 1]):
                self.plotter.set_background('white')
            
            # 截图
            self.plotter.screenshot(file_path)
            
            # 恢复原来的背景色
            if not np.array_equal(original_color, [1, 1, 1]):
                self.plotter.set_background(original_color)
                
            # 移除热点标记（如果有）
            if marker_actor:
                self.plotter.remove_actor(marker_actor)
                
            self.statusBar.showMessage(f"截图已保存至 {file_path}", 5000)
            self.log_debug(f"截图已保存: {file_path}")
            
            return file_path
    
    def toggle_edges(self):
        """切换网格边缘显示"""
        self.update_visualization()
        
    def toggle_axes(self):
        """切换坐标轴显示"""
        if self.show_axes_btn.isChecked():
            self.plotter.show_axes()
        else:
            self.plotter.hide_axes()
    
    def toggle_debug_info(self, state):
        """显示/隐藏调试信息"""
        self.debug_dock.setVisible(state)
        
    def log_debug(self, message):
        """添加调试消息到调试文本框"""
        current_text = self.debug_text.toPlainText()
        self.debug_text.setText(f"{current_text}\n{message}" if current_text else message)
        # 滚动到底部
        self.debug_text.verticalScrollBar().setValue(self.debug_text.verticalScrollBar().maximum())
        
    def on_result_type_changed(self, index):
        """当结果类型改变时的处理函数"""
        try:
            self.log_debug(f"结果类型改变: 索引 = {index}")
            if index >= 0:
                text = self.result_combo.currentText()
                self.log_debug(f"选择的文本: {text}")
                result_type = self.get_current_result_type()
                self.log_debug(f"提取的结果类型: {result_type}")
                
                # 更新分量组合框
                self.populate_component_combo()
                
                # 更新可视化
                self.update_visualization()
        except Exception as e:
            self.log_debug(f"结果类型改变处理异常: {str(e)}")
            self.log_debug(traceback.format_exc())
            
    def get_result_type_chinese_name(self, result_type):
        """获取结果类型的中文名称"""
        result_type_names = {
            'EMS': '杂项可加项（面压力）',
            'ENF': '节点力',
            'ENS': '节点应力',
            'ENG': '单元能量与体积',
            'EEL': '节点弹性应变',
            'ETH': '节点热应变',
            'EUL': '单元欧拉角',
            'EPT': '节点温度',
            'NSL': '节点位移'
        }
        return result_type_names.get(result_type, result_type)

    def load_rst_file(self):
        try:
            file_path, _ = QFileDialog.getOpenFileName(
                self, "选择RST文件", "", "Ansys结果文件 (*.rst);;所有文件 (*.*)"
            )
            
            if not file_path:
                return
                
            self.plotter.clear()
            self.debug_text.clear()
            self.log_debug(f"尝试加载文件: {file_path}")
            self.statusBar.showMessage(f"正在加载 {file_path}...")
            
            # 加载RST文件
            self.rst_file = pymapdl_reader.read_binary(file_path)
            self.log_debug(f"成功加载RST文件")
            
            # 确保截图目录存在
            self.ensure_screenshots_dir()
            
            # 更新界面信息
            info_text = f"文件: {Path(file_path).name}\n{self.rst_file}"
            self.info_label.setText(info_text)
            self.log_debug(info_text)
            
            # 填充结果集下拉框
            self.result_set_combo.clear()
            for i in range(self.rst_file.nsets):
                self.result_set_combo.addItem(f"结果集 {i+1}")
            self.log_debug(f"结果集数量: {self.rst_file.nsets}")
            
            # 填充结果类型下拉框
            self.result_combo.clear()
            available_results = self.rst_file.available_results
            self.log_debug(f"可用结果类型: {available_results}")
            
            for result_type in available_results:
                # 获取结果类型的中文名称
                chinese_name = self.get_result_type_chinese_name(result_type)
                item_text = f"{result_type} - {chinese_name}"
                self.result_combo.addItem(item_text)
                self.log_debug(f"添加结果类型: {item_text}")
                
            # 填充分量下拉框
            self.populate_component_combo()
            
            # 提取模型组件并填充列表
            self.extract_model_components()
            
            # 启用控件
            self.result_type_box.setEnabled(True)
            self.result_set_box.setEnabled(True)
            self.component_box.setEnabled(True)
            self.components_box.setEnabled(True)
            self.show_edges_btn.setEnabled(True)
            self.show_axes_btn.setEnabled(True)
            self.reset_view_action.setEnabled(True)
            self.screenshot_action.setEnabled(True)
            self.analyze_hotspots_action.setEnabled(True)
            self.update_view_btn.setEnabled(True)  # 启用更新视角按钮
            
            # 初始化可视化 - 确保结果类型已选中
            if self.result_combo.count() > 0:
                self.result_combo.setCurrentIndex(0)
                self.update_visualization()
                
            self.statusBar.showMessage(f"成功加载 {Path(file_path).name}", 3000)
            
        except Exception as e:
            self.log_debug(f"加载文件异常: {str(e)}")
            self.log_debug(traceback.format_exc())
            self.statusBar.showMessage("加载文件失败", 3000)
            QMessageBox.critical(self, "错误", f"加载文件时发生错误:\n{str(e)}")

    # 新增：提取模型组件
    def extract_model_components(self):
        try:
            self.components_list.clear()
            self.components = []
            
            # 如果有mesh属性或grid属性，尝试获取组件信息
            if hasattr(self.rst_file, 'grid'):
                grid = self.rst_file.grid
                
                # 尝试从网格中获取component信息
                if hasattr(grid, 'field_data') and grid.field_data:
                    for name, value in grid.field_data.items():
                        if isinstance(name, str) and not name.startswith('_'):
                            self.components.append(name)
                            self.components_list.addItem(name)
                            self.log_debug(f"添加组件: {name}")
                
                # 如果没有找到组件，尝试其他方法提取组件信息
                if not self.components and hasattr(self.rst_file, 'element_components'):
                    for comp_name in self.rst_file.element_components:
                        self.components.append(comp_name)
                        self.components_list.addItem(comp_name)
                        self.log_debug(f"添加元素组件: {comp_name}")
                
                # 如果仍然没有找到组件，尝试从节点组件获取
                if not self.components and hasattr(self.rst_file, 'node_components'):
                    for comp_name in self.rst_file.node_components:
                        self.components.append(comp_name)
                        self.components_list.addItem(comp_name)
                        self.log_debug(f"添加节点组件: {comp_name}")
            
            if not self.components:
                self.log_debug("未找到模型组件")
                self.components_list.addItem("未找到组件")
                
        except Exception as e:
            self.log_debug(f"提取模型组件异常: {str(e)}")
            self.log_debug(traceback.format_exc())

    # 新增：处理组件选择变更
    def on_component_selection_changed(self):
        try:
            selected_items = self.components_list.selectedItems()
            self.selected_components = [item.text() for item in selected_items]
            self.log_debug(f"选中组件: {self.selected_components}")
            
            # 更新可视化以仅显示选定组件
            self.update_visualization()
        except Exception as e:
            self.log_debug(f"组件选择变更处理异常: {str(e)}")
            self.log_debug(traceback.format_exc())

    def update_info_display(self, result_type, component, scalars, title):
        """更新左上角的信息显示"""
        try:
            # 移除之前的信息显示
            if self.info_text_actor is not None:
                self.plotter.remove_actor(self.info_text_actor)
                self.info_text_actor = None
            
            if scalars is not None:
                # 计算统计信息
                min_value = np.min(scalars)
                max_value = np.max(scalars)
                mean_value = np.mean(scalars)
                
                # 格式化信息文本
                info_lines = [
                    f"NODAL SOLUTION",
                    f"STEP={self.current_result_set + 1}",
                    f"SUB ={self.current_result_set + 1}",
                    f"TIME={self.current_result_set + 1}",
                    f"",
                    f"{result_type} ({component})",
                    f"DMX ={max_value:.6f}",
                    f"SMN ={min_value:.6f}",
                    f"SMX ={max_value:.6f}",
                    f"AVG ={mean_value:.6f}"
                ]
                
                # 如果是应变并且设置了许用值，显示额外信息
                if result_type in ['EEL', 'ETH'] and self.allowable_strain is not None:
                    utilization = (max_value / self.allowable_strain) * 100
                    info_lines.extend([
                        f"",
                        f"许用值={self.allowable_strain:.6f}",
                        f"利用率={utilization:.1f}%"
                    ])
                
                info_text = "\n".join(info_lines)
                
                # 添加文本到左上角
                self.info_text_actor = self.plotter.add_text(
                    info_text,
                    position='upper_left',
                    font_size=10,
                    color='black',
                    font='arial'
                )
                
                self.log_debug(f"已更新左上角信息显示: {title}")
            
        except Exception as e:
            self.log_debug(f"更新信息显示异常: {str(e)}")
            self.log_debug(traceback.format_exc())

    def update_visualization(self):
        """根据当前选择更新可视化"""
        if self.rst_file is None:
            self.log_debug("无RST文件，不进行可视化")
            return
            
        try:
            self.plotter.clear()
            
            result_type = self.get_current_result_type()
            if result_type is None:
                self.log_debug("无有效结果类型，停止可视化")
                return
                
            component_idx = self.component_combo.currentIndex()
            component = self.component_combo.currentText()
            
            # 创建分量与索引的映射
            component_mapping = {
                'X方向': 0, 'Y方向': 1, 'Z方向': 2,
                'XY平面': 3, 'YZ平面': 4, 'XZ平面': 5,
                '主值1': '1', '主值2': '2', '主值3': '3',
                '强度': 'Intensity', 'von Mises等效值': 'von Mises',
                '总位移': '总量', '温度': '温度', '标量值': '值'
            }
            
            # 获取处理用的内部分量名称
            internal_component = component_mapping.get(component, component)
            
            self.log_debug(f"更新可视化: 类型={result_type}, 分量={component}(内部名称:{internal_component}, 索引{component_idx}), 结果集={self.current_result_set}")
            self.statusBar.showMessage(f"正在更新可视化: {result_type} - {component}")
            
            # 创建标题
            title = f"{result_type} - {component}"
            
            # 特殊情况处理 - 针对常见结果类型
            if result_type == 'EEL':  # 弹性应变
                self.log_debug("获取弹性应变数据")
                nnum, data = self.rst_file.nodal_elastic_strain(self.current_result_set)
            elif result_type == 'ENS':  # 节点应力
                self.log_debug("获取节点应力数据")
                nnum, data = self.rst_file.nodal_stress(self.current_result_set)
            elif result_type == 'NSL':  # 位移
                self.log_debug("获取位移数据")
                nnum, data = self.rst_file.nodal_solution(self.current_result_set)
                if internal_component == '总量' or component == '总位移':
                    # 计算总位移
                    self.log_debug("计算总位移")
                    scalars = np.sqrt(data[:, 0]**2 + data[:, 1]**2 + data[:, 2]**2)
                    title = "总位移"
                else:
                    # x, y, z 位移分量
                    self.log_debug(f"使用位移分量 {component_idx}")
                    scalars = data[:, component_idx]
                    title = f"位移 - {component}"
            elif result_type == 'EPT':  # 温度
                self.log_debug("获取温度数据")
                nnum, data = self.rst_file.nodal_temperature(self.current_result_set)
                scalars = data
            else:
                # 尝试使用通用方法获取数据
                self.log_debug(f"尝试获取{result_type}的数据")
                try:
                    nnum, data = self.rst_file.nodal_solution(self.current_result_set)
                except:
                    self.log_debug(f"无法获取{result_type}的数据，使用网格几何显示")
                    # 使用几何模式显示
                    grid = self.rst_file.grid
                    
                    # 如果有选中的组件且组件列表不为空，只显示选中的组件
                    if self.selected_components and len(self.components) > 0 and "未找到组件" not in self.components:
                        # 创建和应用组件过滤逻辑...
                        self.apply_component_filter(grid)
                    
                    self.plotter.add_mesh(
                        grid, 
                        show_edges=self.show_edges_btn.isChecked(),
                        color='lightblue',
                        lighting=True
                    )
                    
                    if self.show_axes_btn.isChecked():
                        self.plotter.show_axes()
                    self.plotter.reset_camera()
                    
                    self.log_debug("几何显示完成")
                    self.statusBar.showMessage(f"显示 {result_type} 几何模型", 3000)
                    return
            
            # 如果前面没有设置scalars，处理数据提取标量数据
            if 'scalars' not in locals() and 'data' in locals() and data is not None:
                scalars = self.extract_scalar_data(data, component, internal_component, component_idx)
                if scalars is None:
                    return
            
            # 获取网格并应用组件过滤
            grid = self.rst_file.grid.copy()
            
            # 如果有选中的组件且组件列表不为空，只显示选中的组件
            if self.selected_components and len(self.components) > 0 and "未找到组件" not in self.components:
                grid = self.apply_component_filter(grid)
            
            # 确认我们有scalars数据可以显示
            if 'scalars' in locals() and scalars is not None:
                # 应变/应力云图显示范围设置
                clim = None
                if result_type in ['EEL', 'ETH'] and self.allowable_strain is not None:
                    # 应变显示范围: 0 到 许用值
                    clim = [0, self.allowable_strain]
                    self.log_debug(f"应变云图显示范围: 0 - {self.allowable_strain}")
                    
                # 添加网格到场景
                self.plotter.add_mesh(
                    grid, 
                    scalars=scalars, 
                    show_edges=self.show_edges_btn.isChecked(),
                    cmap='jet',
                    lighting=False,
                    clim=clim,
                    scalar_bar_args={
                        'vertical': False,  # 水平放置颜色条
                        'position_x': 0.1,  # 位置左对齐10%
                        'position_y': 0.01,  # 位置底部对齐1%
                        'width': 0.8,  # 宽度占比80%
                        'height': 0.1,  # 高度占比10%
                        'title_font_size': 12,
                        'label_font_size': 10,
                        'n_labels': 5,
                        'fmt': '%.4f',  # 设置数值格式，保留4位小数
                    }
                )
                
                # 更新左上角信息显示
                self.update_info_display(result_type, component, scalars, title)
                
                self.setWindowTitle(f"桁架自动筛选热点并截图工具 - {title}")
            else:
                # 如果没有标量数据，使用几何模式显示
                self.plotter.add_mesh(
                    grid, 
                    show_edges=self.show_edges_btn.isChecked(),
                    color='lightblue',
                    lighting=True
                )
                
                # 几何显示模式下也显示基本信息
                self.update_info_display(result_type, component, None, f"{result_type} 几何显示")
                
                self.setWindowTitle(f"桁架自动筛选热点并截图工具 - {result_type} 几何显示")
            
            if self.show_axes_btn.isChecked():
                self.plotter.show_axes()
            self.plotter.reset_camera()
            self.log_debug("可视化更新完成")
            self.statusBar.showMessage(f"显示 {title}", 3000)
            
        except Exception as e:
            error_text = f"可视化异常: {str(e)}\n{traceback.format_exc()}"
            self.log_debug(error_text)
            self.statusBar.showMessage("可视化失败", 3000)
            QMessageBox.critical(self, "错误", f"可视化时发生错误:\n{str(e)}")

    def apply_component_filter(self, grid):
        """应用组件过滤"""
        self.log_debug(f"仅显示选中组件: {self.selected_components}")
        
        try:
            # 创建一个掩码以筛选出选定组件的元素
            mask = np.zeros(len(grid.cell_arrays['ansys_elem_num']), dtype=bool)
            
            for comp_name in self.selected_components:
                try:
                    if hasattr(self.rst_file, 'element_components') and comp_name in self.rst_file.element_components:
                        # 获取组件中的元素编号
                        comp_elems = self.rst_file.element_components[comp_name]
                        # 找到这些元素在grid中的索引
                        for elem_num in comp_elems:
                            mask = np.logical_or(mask, grid.cell_arrays['ansys_elem_num'] == elem_num)
                    else:
                        self.log_debug(f"无法找到组件 {comp_name} 的元素")
                except Exception as comp_err:
                    self.log_debug(f"处理组件 {comp_name} 时出错: {str(comp_err)}")
            
            # 提取选定的单元
            if np.any(mask):
                filtered_grid = grid.extract_cells(mask)
                self.log_debug(f"提取了 {np.sum(mask)} 个选定组件的单元")
                return filtered_grid
            else:
                self.log_debug("没有找到任何匹配的单元，显示完整网格")
                return grid
            
        except Exception as e:
            self.log_debug(f"应用组件过滤异常: {str(e)}")
            self.log_debug(traceback.format_exc())
            return grid

    def extract_scalar_data(self, data, component, internal_component, component_idx):
        """从数据中提取标量值"""
        try:
            self.log_debug(f"处理特殊分量: {component} (内部名称: {internal_component})")
            if internal_component in ['1', '2', '3'] or component in ['主值1', '主值2', '主值3']:
                # 主应力/应变
                if internal_component in ['1', '2', '3']:
                    idx = int(internal_component) - 1
                else:
                    idx = int(component[-1]) - 1
                    
                if data.shape[1] > 7 + idx:
                    scalars = data[:, 7 + idx]
                    self.log_debug(f"使用主分量 {component} (列索引 {7+idx})")
                else:
                    self.log_debug(f"数据形状不足 ({data.shape})，无法提取主分量 {component}")
                    scalars = None
            elif internal_component == 'von Mises' or component == 'von Mises等效值':
                # von Mises 等效应力/应变
                if data.shape[1] > 11:  # 如果确实有von Mises列
                    scalars = data[:, 11]
                    self.log_debug("使用von Mises分量 (列索引 11)")
                elif data.shape[1] >= 6:  # 如果至少有6个分量
                    # 计算von Mises等效应变
                    xx, yy, zz = data[:, 0], data[:, 1], data[:, 2]
                    xy, yz, xz = data[:, 3], data[:, 4], data[:, 5]
                    
                    # von Mises应变计算公式
                    scalars = np.sqrt(0.5 * ((xx - yy)**2 + (yy - zz)**2 + (zz - xx)**2 + 
                                           6 * (xy**2 + yz**2 + xz**2)))
                    self.log_debug("计算得到von Mises等效应变")
                else:
                    self.log_debug(f"数据形状不足 ({data.shape})，无法计算von Mises分量")
                    scalars = None
            elif internal_component == 'Intensity' or component == '强度':
                # 应力/应变强度
                if data.shape[1] > 10:
                    scalars = data[:, 10]
                    self.log_debug("使用强度分量 (列索引 10)")
                else:
                    self.log_debug(f"数据形状不足 ({data.shape})，无法提取强度分量")
                    scalars = None
            else:
                # 普通分量 (X方向, Y方向, Z方向, XY平面, YZ平面, XZ平面)
                if data.shape[1] > component_idx:
                    scalars = data[:, component_idx]
                    self.log_debug(f"使用标准分量 (列索引 {component_idx})")
                else:
                    self.log_debug(f"数据形状不足 ({data.shape})，无法提取分量 {component_idx}")
                    scalars = None
                
            if scalars is None:
                QMessageBox.warning(self, "警告", f"所选分量 {component} 不可用")
                self.statusBar.showMessage(f"分量 {component} 不可用", 3000)
                
            return scalars
            
        except Exception as e:
            self.log_debug(f"提取标量数据异常: {str(e)}")
            self.log_debug(traceback.format_exc())
            return None

    def populate_component_combo(self):
        """根据当前结果类型更新分量组合框"""
        try:
            self.component_combo.clear()
            
            # 根据当前选定的结果类型设置可用的分量
            result_type = self.get_current_result_type()
            self.log_debug(f"为结果类型 '{result_type}' 填充分量")
            
            if result_type in ['ENS', 'EEL', 'ETH']:  # 应力或应变
                components = [
                    'X方向', 'Y方向', 'Z方向', 
                    'XY平面', 'YZ平面', 'XZ平面', 
                    '主值1', '主值2', '主值3', 
                    '强度', 'von Mises等效值'
                ]
            elif result_type == 'NSL':  # 位移
                components = ['X方向', 'Y方向', 'Z方向', '总位移']
            elif result_type == 'EPT':  # 温度
                components = ['温度']
            else:
                components = ['标量值']
                
            for component in components:
                self.component_combo.addItem(component)
                self.log_debug(f"  添加分量: {component}")
        except Exception as e:
            self.log_debug(f"填充分量异常: {str(e)}")
            self.log_debug(traceback.format_exc())

    def save_config(self):
        """保存配置信息到文件"""
        config = {
            "allowable_strain": self.allowable_strain,
            "hot_spot_threshold": self.hot_spot_threshold
        }
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            self.log_debug(f"配置已保存到 {self.config_file}")
        except Exception as e:
            self.log_debug(f"保存配置出错: {str(e)}")
            
    def load_config(self):
        """从文件加载配置信息"""
        if not os.path.exists(self.config_file):
            self.log_debug(f"配置文件 {self.config_file} 不存在，使用默认设置")
            return
            
        try:
            with open(self.config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
                
            self.allowable_strain = config.get("allowable_strain")
            self.hot_spot_threshold = config.get("hot_spot_threshold", 0.9)
            
            self.log_debug(f"已加载配置: 许用应变={self.allowable_strain}")
        except Exception as e:
            self.log_debug(f"加载配置出错: {str(e)}")

    def ensure_screenshots_dir(self):
        """确保截图保存目录存在"""
        if not os.path.exists(self.screenshots_dir):
            os.makedirs(self.screenshots_dir)
            self.log_debug(f"创建截图目录: {self.screenshots_dir}")

    def set_allowable_value(self):
        """设置应变许用值"""
        dialog = AllowableValueDialog(self, self.allowable_strain)
        if dialog.exec():
            value = dialog.get_value()
            if value is not None:
                self.allowable_strain = value
                self.log_debug(f"设置应变许用值: {value}")
                self.save_config()
                
                # 如果已经加载了结果文件，更新可视化
                if self.rst_file is not None:
                    self.update_visualization()
            else:
                QMessageBox.warning(self, "警告", "请输入有效的数值")
                
    def analyze_hotspots(self):
        """分析应变热点并自动截图"""
        if self.rst_file is None:
            QMessageBox.warning(self, "警告", "请先加载RST文件")
            return
            
        if self.allowable_strain is None:
            QMessageBox.warning(self, "警告", "请先设置应变许用值")
            return
            
        if not self.components:
            QMessageBox.warning(self, "警告", "请先添加桁架组件")
            return
            
        # 确保截图目录存在
        self.ensure_screenshots_dir()
        
        # 创建当前时间戳文件夹
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        report_dir = os.path.join(self.screenshots_dir, f"热点分析_{timestamp}")
        os.makedirs(report_dir, exist_ok=True)
        
        self.log_debug(f"开始热点分析，结果将保存到 {report_dir}")
        self.statusBar.showMessage("正在分析热点...")
        
        # 初始化热点列表和全局最大值信息
        hot_spots = []
        overall_max_info = None
        overall_max_value = 0
        
        # 遍历所有结果集
        for result_set in range(self.rst_file.nsets):
            self.log_debug(f"分析结果集 {result_set+1}/{self.rst_file.nsets}")
            
            try:
                # 获取弹性应变数据
                nnum, data = self.rst_file.nodal_elastic_strain(result_set)
                
                # 检查数据维度和大小
                self.log_debug(f"应变数据形状: {data.shape}")
                
                # 动态确定von Mises应变或使用替代方案
                if data.shape[1] > 11:  # 如果确实有von Mises列
                    vonmises_strain = data[:, 11]
                    self.log_debug("使用索引11处的von Mises应变")
                elif data.shape[1] >= 6:  # 如果至少有6个分量(xx,yy,zz,xy,yz,xz)
                    # 计算von Mises等效应变的估计值
                    # 这是一种简化计算，可能需要根据实际工程需求调整
                    xx, yy, zz = data[:, 0], data[:, 1], data[:, 2]
                    xy, yz, xz = data[:, 3], data[:, 4], data[:, 5]
                    
                    # von Mises应变计算公式的一种近似
                    vonmises_strain = np.sqrt(0.5 * ((xx - yy)**2 + (yy - zz)**2 + (zz - xx)**2 + 
                                                  6 * (xy**2 + yz**2 + xz**2)))
                    self.log_debug("计算得到von Mises等效应变")
                else:
                    # 如果连基本分量都不够，使用最大主应变
                    if data.shape[1] >= 3:
                        vonmises_strain = np.max(data[:, 0:3], axis=1)
                        self.log_debug("使用最大主应变作为替代")
                    else:
                        # 实在没有合适的数据，就用第一列
                        vonmises_strain = data[:, 0]
                        self.log_debug("使用第一列数据作为替代")
                
                # 查找高于阈值的节点(热点)
                threshold = self.allowable_strain * self.hot_spot_threshold
                hot_indices = np.where(vonmises_strain > threshold)[0]
                
                if len(hot_indices) > 0:
                    # 找到最大值
                    max_idx = np.argmax(vonmises_strain)
                    max_value = vonmises_strain[max_idx]
                    max_node = nnum[max_idx]
                    
                    # 记录热点信息
                    hot_spot_info = {
                        'result_set': result_set,
                        'max_value': max_value,
                        'max_node': max_node,
                        'num_hot_nodes': len(hot_indices),
                        'coordinates': self.rst_file.grid.points[max_idx]
                    }
                    
                    # 添加到热点列表
                    hot_spots.append(hot_spot_info)
                    
                    # 更新全局最大值
                    if max_value > overall_max_value:
                        overall_max_value = max_value
                        overall_max_info = hot_spot_info
                        
                    self.log_debug(f"结果集 {result_set+1}: 发现 {len(hot_indices)} 个热点节点，最大值: {max_value:.6f}")
                else:
                    self.log_debug(f"结果集 {result_set+1}: 未发现热点")
                    
            except Exception as e:
                self.log_debug(f"处理结果集 {result_set+1} 时出错: {str(e)}")
                self.log_debug(traceback.format_exc())  # 添加这行以获取完整错误信息
            
        # 生成分析报告
        if hot_spots:
            self.log_debug(f"找到 {len(hot_spots)} 个热点区域，开始生成截图")
            
            # 保存热点信息
            with open(os.path.join(report_dir, "热点信息.txt"), 'w', encoding='utf-8') as f:
                f.write(f"应变许用值: {self.allowable_strain}\n")
                f.write(f"热点阈值: {self.hot_spot_threshold * 100}% 许用值 ({self.hot_spot_threshold * self.allowable_strain})\n")
                f.write(f"发现热点总数: {len(hot_spots)}\n\n")
                
                for i, spot in enumerate(hot_spots):
                    f.write(f"热点 #{i+1}:\n")
                    f.write(f"  结果集: {spot['result_set']+1}\n")
                    f.write(f"  最大应变值: {spot['max_value']:.6f}\n")
                    f.write(f"  最大值节点: {spot['max_node']}\n")
                    f.write(f"  热点节点数: {spot['num_hot_nodes']}\n")
                    f.write(f"  坐标: {spot['coordinates']}\n")
                    f.write(f"  超出许用值: {(spot['max_value']/self.allowable_strain - 1)*100:.2f}%\n\n")
            
            # 对每个热点生成截图
            for i, spot in enumerate(hot_spots):
                try:
                    # 设置当前结果集
                    self.current_result_set = spot['result_set']
                    self.result_set_combo.setCurrentIndex(spot['result_set'])
                    
                    # 更新可视化设置
                    self.update_visualization()
                    
                    # 获取当前的标量数据用于视角优化
                    try:
                        nnum, data = self.rst_file.nodal_elastic_strain(spot['result_set'])
                        # 计算von Mises应变
                        if data.shape[1] > 11:
                            current_scalars = data[:, 11]
                        elif data.shape[1] >= 6:
                            xx, yy, zz = data[:, 0], data[:, 1], data[:, 2]
                            xy, yz, xz = data[:, 3], data[:, 4], data[:, 5]
                            current_scalars = np.sqrt(0.5 * ((xx - yy)**2 + (yy - zz)**2 + (zz - xx)**2 + 
                                                          6 * (xy**2 + yz**2 + xz**2)))
                        else:
                            current_scalars = np.max(data[:, 0:min(3, data.shape[1])], axis=1)
                    except:
                        current_scalars = None
                    
                    # 重置视图，确保可以看到完整模型
                    self.plotter.reset_camera()
                    
                    # 检查是否启用智能视角
                    use_smart_view = self.smart_view_action.isChecked()
                    
                    # 获取用户选择的旋转参数
                    rotation_axis_text = self.rotation_axis_combo.currentText()
                    rotation_angle = self.rotation_angle_spin.value()
                    
                    # 转换旋转轴文本为相应的轴标识
                    rotation_axis = None
                    if rotation_axis_text == "X轴":
                        rotation_axis = 'x'
                    elif rotation_axis_text == "Y轴":
                        rotation_axis = 'y'
                    elif rotation_axis_text == "Z轴":
                        rotation_axis = 'z'
                    # "无旋转" 对应 rotation_axis = None
                    
                    if use_smart_view:
                        # 保存全局视图截图（使用最佳视角）
                        self.log_debug(f"为热点{i+1}寻找最佳全局视角...")
                        best_global_angle = self.find_best_view_angle(spot['coordinates'], current_scalars)
                        self.set_optimal_camera_view(spot['coordinates'], best_global_angle, zoom_factor=0.8, 
                                                   rotation_axis=rotation_axis, rotation_angle=rotation_angle)
                    else:
                        # 使用传统视角，但仍可应用旋转
                        self.log_debug(f"为热点{i+1}使用传统视角...")
                        if rotation_axis:
                            # 应用用户选择的旋转到默认视角
                            default_view = [1, 1, 1]  # 默认等轴视角
                            self.set_optimal_camera_view(spot['coordinates'], default_view, zoom_factor=0.8,
                                                       rotation_axis=rotation_axis, rotation_angle=rotation_angle)
                    
                    global_view_path = os.path.join(report_dir, f"热点{i+1}_全局视图.png")
                    self.take_screenshot(global_view_path, True, spot['coordinates'])
                    self.log_debug(f"已保存全局视图截图: {global_view_path}")
                    
                    if use_smart_view:
                        # 聚焦到热点位置（局部视图，使用更优的视角）
                        self.log_debug(f"为热点{i+1}寻找最佳局部视角...")
                        best_local_angle = self.find_best_view_angle(spot['coordinates'], current_scalars)
                        self.set_optimal_camera_view(spot['coordinates'], best_local_angle, zoom_factor=0.2,
                                                   rotation_axis=rotation_axis, rotation_angle=rotation_angle)
                    else:
                        # 使用传统聚焦方法，但仍可应用旋转
                        if rotation_axis:
                            default_view = [1, 1, 1]  # 默认等轴视角
                            self.set_optimal_camera_view(spot['coordinates'], default_view, zoom_factor=0.2,
                                                       rotation_axis=rotation_axis, rotation_angle=rotation_angle)
                        else:
                            self.focus_on_hotspot(spot['coordinates'])
                    
                    # 添加热点标记
                    actor = self.add_hotspot_marker(spot['coordinates'])
                    
                    # 保存局部视图截图
                    local_view_path = os.path.join(report_dir, f"热点{i+1}_局部视图.png")
                    self.take_screenshot(local_view_path, True, spot['coordinates'])
                    self.log_debug(f"已保存局部视图截图: {local_view_path}")
                    
                    # 移除热点标记
                    self.plotter.remove_actor(actor)
                    
                except Exception as e:
                    self.log_debug(f"热点 #{i+1} 截图生成失败: {str(e)}")
                    self.log_debug(traceback.format_exc())
            
            self.statusBar.showMessage(f"热点分析完成，已保存 {len(hot_spots)} 个热点区域截图", 5000)
            
            # 如果存在全局最大值，返回到该视图
            if overall_max_info:
                self.current_result_set = overall_max_info['result_set']
                self.result_set_combo.setCurrentIndex(overall_max_info['result_set'])
                self.update_visualization()
                
                # 获取最大值对应的标量数据
                try:
                    nnum, data = self.rst_file.nodal_elastic_strain(overall_max_info['result_set'])
                    if data.shape[1] > 11:
                        final_scalars = data[:, 11]
                    elif data.shape[1] >= 6:
                        xx, yy, zz = data[:, 0], data[:, 1], data[:, 2]
                        xy, yz, xz = data[:, 3], data[:, 4], data[:, 5]
                        final_scalars = np.sqrt(0.5 * ((xx - yy)**2 + (yy - zz)**2 + (zz - xx)**2 + 
                                                    6 * (xy**2 + yz**2 + xz**2)))
                    else:
                        final_scalars = np.max(data[:, 0:min(3, data.shape[1])], axis=1)
                except:
                    final_scalars = None
                
                # 获取用户选择的旋转参数（用于全局最大热点显示）
                rotation_axis_text = self.rotation_axis_combo.currentText()
                rotation_angle = self.rotation_angle_spin.value()
                
                # 转换旋转轴文本为相应的轴标识
                rotation_axis = None
                if rotation_axis_text == "X轴":
                    rotation_axis = 'x'
                elif rotation_axis_text == "Y轴":
                    rotation_axis = 'y'
                elif rotation_axis_text == "Z轴":
                    rotation_axis = 'z'
                # "无旋转" 对应 rotation_axis = None
                
                # 设置最佳视角显示全局最大热点
                if self.smart_view_action.isChecked():
                    best_final_angle = self.find_best_view_angle(overall_max_info['coordinates'], final_scalars)
                    self.set_optimal_camera_view(overall_max_info['coordinates'], best_final_angle, zoom_factor=0.2,
                                               rotation_axis=rotation_axis, rotation_angle=rotation_angle)
                else:
                    if rotation_axis:
                        # 应用用户选择的旋转到默认视角
                        default_view = [1, 1, 1]  # 默认等轴视角
                        self.set_optimal_camera_view(overall_max_info['coordinates'], default_view, zoom_factor=0.2,
                                                   rotation_axis=rotation_axis, rotation_angle=rotation_angle)
                    else:
                        self.focus_on_hotspot(overall_max_info['coordinates'])
                self.add_hotspot_marker(overall_max_info['coordinates'])
        else:
            self.log_debug("未发现任何热点")
            self.statusBar.showMessage("未发现任何热点", 5000)
            
        return report_dir
        
    def focus_on_hotspot(self, coordinates):
        """聚焦到热点坐标"""
        # 计算模型尺寸，用于确定适当的放大范围
        bounds = np.array(self.rst_file.grid.bounds)
        model_size = bounds[1::2] - bounds[::2]
        model_diagonal = np.linalg.norm(model_size)
        
        # 设置焦点
        focal_point = coordinates
        
        # 计算相机位置 - 向后一定距离
        normal = np.array([1, 1, 1])  # 使用对角线方向
        normal = normal / np.linalg.norm(normal)
        
        # 相机位置设置为离焦点一定距离
        zoom_factor = 0.2  # 控制局部视图范围，数值越小视野越窄
        camera_distance = model_diagonal * zoom_factor
        position = focal_point + normal * camera_distance
        
        # 设置相机
        self.plotter.camera_position = [position, focal_point, [0, 0, 1]]
        self.plotter.reset_camera_clipping_range()
    
    def find_best_view_angle(self, hotspot_coords, scalars=None):
        """找到显示热点红温区的最佳正视图角度"""
        if scalars is None:
            # 如果没有提供标量数据，使用默认角度
            return [1, 1, 1]
        
        # 优先使用专门的红温区检测方法
        optimal_direction = self.find_optimal_frontal_view(hotspot_coords, scalars)
        
        if optimal_direction is not None:
            self.log_debug(f"使用红温区优化方向: {optimal_direction}")
            return optimal_direction
        
        # 如果红温区检测失败，回退到表面法向量方法
        high_strain_indices = np.where(scalars > self.allowable_strain * 0.8)[0]
        
        if len(high_strain_indices) == 0:
            self.log_debug("未找到高应变区域，使用默认视角")
            return [1, 1, 1]
        
        high_strain_coords = self.rst_file.grid.points[high_strain_indices]
        
        # 计算高应变区域的表面法向量
        surface_normal = self.calculate_hotspot_surface_normal(hotspot_coords, high_strain_coords)
        
        if surface_normal is not None:
            self.log_debug(f"计算得到表面法向量: {surface_normal}")
            return surface_normal
        else:
            # 最后回退到传统的多角度评估方法
            self.log_debug("回退到传统多角度评估")
            return self.find_best_view_angle_legacy(hotspot_coords, scalars)
    
    def calculate_hotspot_surface_normal(self, hotspot_coords, high_strain_coords):
        """计算热点区域的表面法向量"""
        try:
            # 找到距离热点最近的高应变点
            distances = np.linalg.norm(high_strain_coords - hotspot_coords, axis=1)
            nearest_indices = np.argsort(distances)[:min(10, len(distances))]  # 取最近的10个点
            nearest_points = high_strain_coords[nearest_indices]
            
            if len(nearest_points) < 3:
                self.log_debug("高应变点数量不足，无法计算表面法向量")
                return None
            
            # 使用PCA（主成分分析）来估计表面法向量
            # 首先将点集中心化
            centroid = np.mean(nearest_points, axis=0)
            centered_points = nearest_points - centroid
            
            # 计算协方差矩阵
            cov_matrix = np.cov(centered_points.T)
            
            # 计算特征向量和特征值
            eigenvalues, eigenvectors = np.linalg.eigh(cov_matrix)
            
            # 最小特征值对应的特征向量就是表面法向量
            normal_vector = eigenvectors[:, np.argmin(eigenvalues)]
            
            # 确保法向量指向远离模型中心的方向
            model_center = np.mean(self.rst_file.grid.points, axis=0)
            to_model_center = model_center - hotspot_coords
            
            if np.dot(normal_vector, to_model_center) > 0:
                normal_vector = -normal_vector
            
            # 标准化
            normal_vector = normal_vector / np.linalg.norm(normal_vector)
            
            self.log_debug(f"计算表面法向量成功: {normal_vector}")
            return normal_vector
            
        except Exception as e:
            self.log_debug(f"计算表面法向量失败: {str(e)}")
            return None
    
    def find_best_view_angle_legacy(self, hotspot_coords, scalars):
        """传统的多角度评估方法（备用）"""
        # 计算模型尺寸
        bounds = np.array(self.rst_file.grid.bounds)
        model_size = bounds[1::2] - bounds[::2]
        model_diagonal = np.linalg.norm(model_size)
        
        # 定义候选视角，重点关注正交方向以获得正视图
        candidate_angles = [
            [1, 0, 0],    # +X轴方向
            [-1, 0, 0],   # -X轴方向
            [0, 1, 0],    # +Y轴方向
            [0, -1, 0],   # -Y轴方向
            [0, 0, 1],    # +Z轴方向
            [0, 0, -1],   # -Z轴方向
            # 添加一些稍微倾斜的角度以获得更好的视觉效果
            [0.9, 0.1, 0.1],
            [-0.9, 0.1, 0.1],
            [0.1, 0.9, 0.1],
            [0.1, -0.9, 0.1],
            [0.1, 0.1, 0.9],
            [0.1, 0.1, -0.9],
        ]
        
        best_angle = [1, 1, 1]
        best_score = 0
        
        # 获取高应变区域的节点
        threshold = self.allowable_strain * 0.8
        high_strain_indices = np.where(scalars > threshold)[0]
        high_strain_coords = self.rst_file.grid.points[high_strain_indices]
        
        for angle in candidate_angles:
            # 标准化方向向量
            direction = np.array(angle, dtype=float)
            direction = direction / np.linalg.norm(direction)
            
            # 计算相机位置
            camera_distance = model_diagonal * 0.3
            camera_pos = hotspot_coords + direction * camera_distance
            
            # 计算视线方向（从相机到热点）
            view_direction = hotspot_coords - camera_pos
            view_direction = view_direction / np.linalg.norm(view_direction)
            
            # 评估这个角度的质量
            score = self.evaluate_view_angle_for_frontal_view(camera_pos, hotspot_coords, high_strain_coords, view_direction)
            
            if score > best_score:
                best_score = score
                best_angle = direction
                
        self.log_debug(f"传统方法选择最佳视角: {best_angle}, 评分: {best_score:.3f}")
        return best_angle
    
    def evaluate_view_angle_for_frontal_view(self, camera_pos, hotspot_coords, high_strain_coords, view_direction):
        """评估视角质量，专注于获得正面视图"""
        score = 0
        
        if len(high_strain_coords) == 0:
            return 0
        
        # 1. 高应变区域的正面可见性（权重：60%）
        frontal_visibility_score = 0
        total_points = len(high_strain_coords)
        
        # 计算高应变区域的中心点
        strain_center = np.mean(high_strain_coords, axis=0)
        
        # 计算从相机到应变中心的向量
        to_strain_center = strain_center - camera_pos
        to_strain_center = to_strain_center / np.linalg.norm(to_strain_center)
        
        # 检查视线方向与到应变中心方向的一致性
        center_alignment = np.dot(view_direction, to_strain_center)
        frontal_visibility_score += max(0, center_alignment) * 0.5
        
        # 检查高应变点的整体可见性
        for coord in high_strain_coords:
            to_point = coord - camera_pos
            to_point = to_point / np.linalg.norm(to_point)
            angle_cos = np.dot(view_direction, to_point)
            frontal_visibility_score += max(0, angle_cos) * 0.5
        
        frontal_visibility_score = frontal_visibility_score / (total_points + 1)
        score += frontal_visibility_score * 0.6
        
        # 2. 正交性评估（权重：25%）
        # 倾向于选择与主坐标轴接近正交的视角
        main_axes = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1]])
        best_orthogonal_score = 0
        
        for axis in main_axes:
            # 计算视线方向与各主轴的夹角
            axis_alignment = abs(np.dot(view_direction, axis))
            # 接近1表示平行于轴（正交视图），这是我们想要的
            best_orthogonal_score = max(best_orthogonal_score, axis_alignment)
        
        score += best_orthogonal_score * 0.25
        
        # 3. 距离合理性（权重：15%）
        # 确保相机不会太近或太远
        distance_to_hotspot = np.linalg.norm(camera_pos - hotspot_coords)
        bounds = np.array(self.rst_file.grid.bounds)
        model_diagonal = np.linalg.norm(bounds[1::2] - bounds[::2])
        
        ideal_distance = model_diagonal * 0.3
        distance_ratio = min(distance_to_hotspot / ideal_distance, ideal_distance / distance_to_hotspot)
        distance_score = max(0, 1.0 - abs(1.0 - distance_ratio))
        score += distance_score * 0.15
        
        return score
    
    def find_optimal_frontal_view(self, hotspot_coords, scalars):
        """专门为红温区寻找最佳正面视角"""
        if scalars is None:
            return [1, 0, 0]  # 默认X轴正方向
        
        # 1. 识别红温区（高应变区域）
        red_zone_threshold = self.allowable_strain * 0.9  # 使用90%许用值作为红温区阈值
        red_zone_indices = np.where(scalars >= red_zone_threshold)[0]
        
        if len(red_zone_indices) == 0:
            self.log_debug("未找到红温区，使用默认视角")
            return [1, 0, 0]
        
        # 2. 获取红温区的坐标
        red_zone_coords = self.rst_file.grid.points[red_zone_indices]
        
        # 3. 计算红温区的中心和分布
        red_zone_center = np.mean(red_zone_coords, axis=0)
        
        # 4. 计算红温区的主分布方向
        # 使用主成分分析找到红温区的主要分布方向
        centered_coords = red_zone_coords - red_zone_center
        cov_matrix = np.cov(centered_coords.T)
        eigenvalues, eigenvectors = np.linalg.eigh(cov_matrix)
        
        # 选择第一主成分方向作为红温区的主法向量
        main_direction = eigenvectors[:, -1]  # 最大特征值对应的特征向量
        
        # 5. 定义候选视角，包括与主方向垂直的方向
        candidate_directions = []
        
        # 主方向的正负两个方向
        candidate_directions.append(main_direction)
        candidate_directions.append(-main_direction)
        
        # 寻找与主方向垂直的方向
        # 选择一个不平行于主方向的向量
        if abs(main_direction[2]) < 0.9:  # 如果主方向不太平行于Z轴
            perp1 = np.cross(main_direction, [0, 0, 1])
        else:  # 如果主方向接近Z轴，使用Y轴
            perp1 = np.cross(main_direction, [0, 1, 0])
        
        perp1 = perp1 / np.linalg.norm(perp1)
        perp2 = np.cross(main_direction, perp1)
        perp2 = perp2 / np.linalg.norm(perp2)
        
        # 添加垂直方向
        candidate_directions.extend([perp1, -perp1, perp2, -perp2])
        
        # 添加一些标准方向作为候选
        standard_directions = [
            [1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1],
            [1, 1, 0], [-1, 1, 0], [1, -1, 0], [-1, -1, 0]
        ]
        
        for direction in standard_directions:
            direction = np.array(direction, dtype=float)
            direction = direction / np.linalg.norm(direction)
            candidate_directions.append(direction)
        
        # 6. 评估每个候选方向
        best_direction = [1, 0, 0]
        best_score = 0
        
        for direction in candidate_directions:
            score = self.evaluate_frontal_view_quality(
                direction, hotspot_coords, red_zone_coords, red_zone_center
            )
            
            if score > best_score:
                best_score = score
                best_direction = direction
        
        self.log_debug(f"红温区最佳正面视角: {best_direction}, 评分: {best_score:.3f}")
        return best_direction
    
    def evaluate_frontal_view_quality(self, view_direction, hotspot_coords, red_zone_coords, red_zone_center):
        """评估正面视角质量"""
        score = 0
        
        # 计算模型尺寸
        bounds = np.array(self.rst_file.grid.bounds)
        model_size = bounds[1::2] - bounds[::2]
        model_diagonal = np.linalg.norm(model_size)
        
        # 计算相机位置
        camera_distance = model_diagonal * 0.3
        camera_pos = hotspot_coords + view_direction * camera_distance
        
        # 1. 评估红温区的正面可见性（权重：60%）
        frontal_score = 0
        for coord in red_zone_coords:
            # 计算从相机到该点的向量
            to_point = coord - camera_pos
            to_point_norm = to_point / np.linalg.norm(to_point)
            
            # 计算与视线方向的夹角余弦值（接近-1表示正面朝向相机）
            angle_cos = np.dot(-view_direction, to_point_norm)
            frontal_score += max(0, angle_cos)
        
        frontal_score = frontal_score / len(red_zone_coords)
        score += frontal_score * 0.6
        
        # 2. 评估红温区在视野中的分布（权重：25%）
        # 计算红温区在垂直于视线方向的平面上的投影分布
        # 这里简化为计算红温区坐标的方差
        projected_coords = []
        up_vector = np.array([0, 0, 1])
        if abs(np.dot(view_direction, up_vector)) > 0.9:
            up_vector = np.array([0, 1, 0])
        
        right_vector = np.cross(view_direction, up_vector)
        right_vector = right_vector / np.linalg.norm(right_vector)
        up_vector = np.cross(right_vector, view_direction)
        
        for coord in red_zone_coords:
            relative_pos = coord - camera_pos
            proj_x = np.dot(relative_pos, right_vector)
            proj_y = np.dot(relative_pos, up_vector)
            projected_coords.append([proj_x, proj_y])
        
        projected_coords = np.array(projected_coords)
        distribution_score = 1.0 / (1.0 + np.std(projected_coords))  # 分布越均匀得分越高
        score += distribution_score * 0.25
        
        # 3. 避免极端角度（权重：15%）
        # 倾向于选择与坐标轴有一定角度但不平行的方向
        angle_penalty = 0
        main_axes = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1]])
        
        for axis in main_axes:
            angle_cos = abs(np.dot(view_direction, axis))
            if angle_cos > 0.95:  # 太平行于坐标轴
                angle_penalty += 0.5
            elif angle_cos < 0.1:  # 太垂直于坐标轴
                angle_penalty += 0.2
        
        angle_score = max(0, 1.0 - angle_penalty)
        score += angle_score * 0.15
        
        return score
    
    def get_rotation_matrix(self, axis, angle_degrees=90):
        """获取绕指定轴的旋转矩阵"""
        angle = np.radians(angle_degrees)
        cos_a = np.cos(angle)
        sin_a = np.sin(angle)
        
        if axis.lower() == 'x':
            # 绕X轴旋转
            return np.array([
                [1, 0, 0],
                [0, cos_a, -sin_a],
                [0, sin_a, cos_a]
            ])
        elif axis.lower() == 'y':
            # 绕Y轴旋转
            return np.array([
                [cos_a, 0, sin_a],
                [0, 1, 0],
                [-sin_a, 0, cos_a]
            ])
        elif axis.lower() == 'z':
            # 绕Z轴旋转
            return np.array([
                [cos_a, -sin_a, 0],
                [sin_a, cos_a, 0],
                [0, 0, 1]
            ])
        else:
            # 返回单位矩阵（无旋转）
            return np.eye(3)

    def set_optimal_camera_view(self, hotspot_coords, view_direction, zoom_factor=0.2, rotation_axis=None, rotation_angle=90):
        """设置最优相机视角
        
        参数:
        - hotspot_coords: 热点坐标
        - view_direction: 视角方向
        - zoom_factor: 缩放因子
        - rotation_axis: 旋转轴 ('x', 'y', 'z', None)
        - rotation_angle: 旋转角度（度）
        """
        # 计算模型尺寸
        bounds = np.array(self.rst_file.grid.bounds)
        model_size = bounds[1::2] - bounds[::2]
        model_diagonal = np.linalg.norm(model_size)
        
        # 设置焦点
        focal_point = hotspot_coords
        
        # 标准化视角方向
        direction = np.array(view_direction, dtype=float)
        direction = direction / np.linalg.norm(direction)
        
        # 应用旋转（如果指定了旋转轴）
        if rotation_axis is not None:
            rotation_matrix = self.get_rotation_matrix(rotation_axis, rotation_angle)
            rotated_direction = rotation_matrix @ direction
            self.log_debug(f"应用{rotation_axis.upper()}轴{rotation_angle}度旋转")
            self.log_debug(f"原始方向: {direction}")
            self.log_debug(f"旋转后方向: {rotated_direction}")
        else:
            rotated_direction = direction
            self.log_debug("未应用旋转")
        
        # 计算相机位置
        camera_distance = model_diagonal * zoom_factor
        camera_position = focal_point + rotated_direction * camera_distance
        
        # 计算上方向向量
        up_vector = np.array([0, 0, 1])
        if abs(np.dot(rotated_direction, up_vector)) > 0.9:  # 几乎平行
            up_vector = np.array([0, 1, 0])
            
        # 如果应用了旋转，同样旋转上方向向量
        if rotation_axis is not None:
            rotation_matrix = self.get_rotation_matrix(rotation_axis, rotation_angle)
            rotated_up_vector = rotation_matrix @ up_vector
        else:
            rotated_up_vector = up_vector
        
        # 设置相机位置和方向
        self.plotter.camera_position = [camera_position, focal_point, rotated_up_vector]
        self.plotter.reset_camera_clipping_range()
        
        self.log_debug(f"设置相机位置: {camera_position}, 焦点: {focal_point}, 上向量: {rotated_up_vector}")

    def add_hotspot_marker(self, coordinates):
        """在热点位置添加标记"""
        # 创建一个红色箭头指向热点
        start_point = coordinates + np.array([0, 0, 0.05])  # 稍微偏移起点
        end_point = coordinates
        
        # 添加点标记
        actor = self.plotter.add_points(
            np.array([coordinates]),
            color='red',
            point_size=15,
            render_points_as_spheres=True
        )
        
        # 添加箭头 - 简化版本，仅使用位置和颜色参数
        arrow = self.plotter.add_arrows(
            start_point.reshape((1, 3)),  # 确保形状是(1, 3)
            end_point.reshape((1, 3)),    # 确保形状是(1, 3)
            color='red'
        )
        
        # 添加文本标签
        self.plotter.add_point_labels(
            [coordinates],
            ['热点'],
            font_size=14,
            text_color='red',
            always_visible=True
        )
        
        return actor  # 返回标记的actor，用于后续可能的移除操作

    def update_result_set(self):
        if self.rst_file is None:
            return
        
        try:
            old_set = self.current_result_set
            self.current_result_set = self.result_set_combo.currentIndex()
            self.log_debug(f"结果集更改: {old_set} -> {self.current_result_set}")
            self.update_visualization()
        except Exception as e:
            self.log_debug(f"更新结果集异常: {str(e)}")
            self.log_debug(traceback.format_exc())

    def get_current_result_type(self):
        """获取当前选中的结果类型代码"""
        if self.result_combo.currentIndex() < 0:
            self.log_debug("当前未选择结果类型")
            return None
            
        text = self.result_combo.currentText()
        # 文本格式是"ENG - 单元能量与体积"
        # 提取第一部分作为结果类型代码
        if ' - ' in text:
            result_type = text.split(' - ')[0].strip()
            self.log_debug(f"提取结果类型: '{text}' -> '{result_type}'")
            return result_type
        elif ':' in text:  # 保持向后兼容
            result_type = text.split(':')[0].strip()
            self.log_debug(f"提取结果类型: '{text}' -> '{result_type}'")
            return result_type
        else:
            self.log_debug(f"无法解析结果类型文本: '{text}'")
            return text  # 返回整个文本，以防万一

    def update_camera_view(self):
        """根据当前选择的旋转轴和角度更新相机视角"""
        if self.rst_file is None:
            return
        
        try:
            # 获取当前旋转参数
            rotation_axis_text = self.rotation_axis_combo.currentText()
            rotation_angle = self.rotation_angle_spin.value()
            
            # 转换旋转轴文本为相应的轴标识
            rotation_axis = None
            if rotation_axis_text == "X轴":
                rotation_axis = 'x'
            elif rotation_axis_text == "Y轴":
                rotation_axis = 'y'
            elif rotation_axis_text == "Z轴":
                rotation_axis = 'z'
            
            # 如果没有选择旋转轴，只重置相机
            if rotation_axis is None:
                self.plotter.reset_camera()
                self.log_debug("重置相机视图")
                return
                
            # 获取当前相机位置
            current_position = self.plotter.camera_position
            
            # 如果有当前位置信息
            if current_position and len(current_position) >= 2:
                # 焦点通常是模型中心
                focal_point = current_position[1]
                
                # 计算模型尺寸
                bounds = np.array(self.rst_file.grid.bounds)
                model_size = bounds[1::2] - bounds[::2]
                model_diagonal = np.linalg.norm(model_size)
                
                # 确定观察方向（默认为等轴测方向）
                view_direction = np.array([1, 1, 1])
                view_direction = view_direction / np.linalg.norm(view_direction)
                
                # 应用旋转
                rotation_matrix = self.get_rotation_matrix(rotation_axis, rotation_angle)
                rotated_direction = rotation_matrix @ view_direction
                
                # 计算相机位置
                camera_distance = model_diagonal * 0.6  # 使用适当的距离系数
                camera_position = focal_point + rotated_direction * camera_distance
                
                # 计算上方向向量
                up_vector = np.array([0, 0, 1])
                if abs(np.dot(rotated_direction, up_vector)) > 0.9:  # 几乎平行
                    up_vector = np.array([0, 1, 0])
                    
                # 如果应用了旋转，同样旋转上方向向量
                rotated_up_vector = rotation_matrix @ up_vector
                
                # 设置相机位置和方向
                self.plotter.camera_position = [camera_position, focal_point, rotated_up_vector]
                self.plotter.reset_camera_clipping_range()
                
                self.log_debug(f"已应用{rotation_axis.upper()}轴{rotation_angle}度旋转")
            else:
                # 如果没有当前相机位置，仅重置相机
                self.plotter.reset_camera()
                self.log_debug("重置相机视图（无当前相机位置信息）")
                
        except Exception as e:
            self.log_debug(f"更新相机视角出错: {str(e)}")
            self.log_debug(traceback.format_exc())

if __name__ == "__main__":
    app = QApplication(sys.argv)
    
    # 应用样式表
    app.setStyle("Fusion")  # 使用Fusion风格，跨平台一致性好
    
    # 设置应用图标
    #icon_path = "D:\\XMH_PROJECT\\Python\\pyansys\\logo.ico"
    #app.setWindowIcon(QIcon(icon_path))
    
    # 加载应用
    window = AnsysViewer()
    
    # 设置全局样式表
    app.setStyleSheet("""
        QMainWindow {
            background-color: #f5f5f5;
        }
        QGroupBox {
            font-weight: bold;
            border: 1px solid #c0c0c0;
            border-radius: 6px;
            margin-top: 12px;
            padding-top: 10px;
        }
        QGroupBox::title {
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 3px;
        }
        QPushButton {
            background-color: #4c8bf5;
            color: white;
            border-radius: 4px;
            padding: 5px 15px;
            font-weight: bold;
        }
        QPushButton:hover {
            background-color: #6c9ff5;
        }
        QPushButton:pressed {
            background-color: #3c7be5;
        }
        QComboBox {
            border: 1px solid #c0c0c0;
            border-radius: 4px;
            padding: 3px 15px 3px 5px;
            min-width: 6em;
        }
        QListWidget, QTextEdit {
            border: 1px solid #c0c0c0;
            border-radius: 4px;
        }
        QTabWidget::pane {
            border: 1px solid #c0c0c0;
            border-radius: 4px;
        }
        QTabBar::tab {
            background-color: #e0e0e0;
            border: 1px solid #c0c0c0;
            border-bottom: none;
            border-top-left-radius: 4px;
            border-top-right-radius: 4px;
            padding: 6px 12px;
            margin-right: 2px;
        }
        QTabBar::tab:selected {
            background-color: #f5f5f5;
            border-bottom: 1px solid #f5f5f5;
        }
        QToolBar {
            background-color: #f0f0f0;
            border-bottom: 1px solid #c0c0c0;
        }
        QStatusBar {
            background-color: #f0f0f0;
        }
    """)
    
    window.show()
    # 设置窗口图标
    #window.setWindowIcon(QIcon(icon_path))
    sys.exit(app.exec())
