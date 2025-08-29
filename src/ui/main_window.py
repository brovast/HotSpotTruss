#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import json
from PySide6.QtWidgets import (QMainWindow, QMessageBox, QFileDialog, 
                               QDialog, QListWidget, QVBoxLayout, 
                               QHBoxLayout, QPushButton, QLabel,
                               QDialogButtonBox, QApplication, QWidget,
                               QSplitter, QGroupBox, QComboBox, QSpinBox,
                               QCheckBox, QTextEdit, QFrame, QGridLayout,
                               QSlider, QProgressBar, QTabWidget, QScrollArea,QLineEdit)
from PySide6.QtCore import Qt, Slot, QThread, Signal, QTimer
from PySide6.QtGui import QIcon, QFont, QPalette, QColor
from pathlib import Path
import pandas as pd
import numpy as np

from src.core.pyvista_widget import PyVistaViewerWidget
from src.core.ansys_viewer import AnsysResultsViewer, AnsysExampleLoader
from src.core.hotspot_auto_recognition import HotspotAutoRecognitionWidget


class MainWindow(QMainWindow):
    """桁架疲劳自动筛选热点截图工具"""
    
    def __init__(self):
        super().__init__()
        self.viewer = AnsysResultsViewer()
        # 热点桁架计算器相关
        self.config_file = "hotspot_config.json"
        self.excel_data = {}
        
        self.setup_ui()
        self.setup_connections()
        self.load_hotspot_config()
        self.load_diff_config()  # 加载热点差值配置
        
    def get_hotspot_calculation_results(self):
        """获取热点计算结果"""
        try:
            if hasattr(self, 'hotspot_result_text') and self.hotspot_result_text.toPlainText():
                return self.hotspot_result_text.toPlainText()
            return None
        except Exception as e:
            print(f"获取热点计算结果失败: {e}")
            return None
    
    def get_hotspot_calculation_data(self):
        """获取解析后的热点计算数据 - 供其他组件调用"""
        try:
            if not hasattr(self, 'hotspot_result_text') or not self.hotspot_result_text.toPlainText():
                return []
            
            result_text = self.hotspot_result_text.toPlainText()
            results = []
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
                                    
                                results.append({
                                    'name': name,
                                    'value': value,
                                    'unit': 'MPa'  # 假设单位为MPa
                                })
                            except ValueError:
                                continue
                                
                    except Exception as e:
                        continue
            
            return results
            
        except Exception as e:
            print(f"解析热点计算数据失败: {e}")
            return []
        
    def setup_ui(self):
        """设置UI"""
        self.setWindowTitle("桁架疲劳自动筛选热点截图工具_v1.0.8")
        self.setGeometry(100, 100, 1400, 900)
        # 窗口居中显示
        self.center_on_screen()
        
        # 创建中央部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 创建主布局
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)
        
        # 创建分割器
        splitter = QSplitter(Qt.Horizontal)
        main_layout.addWidget(splitter)
        
        # 左侧控制面板（使用标签页）
        left_panel = self.create_left_panel()
        splitter.addWidget(left_panel)
        
        # 右侧3D视图
        right_panel = self.create_right_panel()
        splitter.addWidget(right_panel)
        
        # 设置分割器比例（左侧35%，右侧65%）
        splitter.setSizes([250, 600])
        splitter.setStretchFactor(0, 0)  # 左侧不拉伸
        splitter.setStretchFactor(1, 1)  # 右侧可拉伸
        
        # 创建菜单栏
        # self.create_menu_bar()
        
        # 创建状态栏
        self.create_status_bar()
        
    def center_on_screen(self):
        """将窗口居中显示在屏幕上"""
        try:
            # 获取屏幕几何信息
            screen = QApplication.primaryScreen()
            screen_geometry = screen.availableGeometry()

            # 获取窗口几何信息
            window_geometry = self.frameGeometry()

            # 计算居中位置
            center_point = screen_geometry.center()
            window_geometry.moveCenter(center_point)

            # 移动窗口到居中位置
            self.move(window_geometry.topLeft())

        except Exception as e:
            print(f"窗口居中失败: {e}")
            # 如果居中失败，使用默认位置
            self.move(100, 100)
        
    def create_left_panel(self):
        """创建左侧控制面板（标签页布局）"""
        # 使用标签页控件
        self.tab_widget = QTabWidget()
        self.tab_widget.setMinimumWidth(400)
        self.tab_widget.setMaximumWidth(600)
        
        # 热点计算器标签页
        hotspot_tab = self.create_hotspot_calculator_tab()
        self.tab_widget.addTab(hotspot_tab, "热点计算")
        
        # 热点差值标签页
        hotspot_diff_tab = self.create_hotspot_diff_tab()
        self.tab_widget.addTab(hotspot_diff_tab, "热点差值")
        
        # 热点自动识别标签页
        hotspot_auto_tab = self.create_hotspot_auto_recognition_tab()
        self.tab_widget.addTab(hotspot_auto_tab, "热点识别")
        
        # ANSYS查看器标签页
        ansys_tab = self.create_ansys_viewer_tab()
        self.tab_widget.addTab(ansys_tab, "结果查看器")
        
        return self.tab_widget
    
    def create_hotspot_calculator_tab(self):
        """热点计算标签页"""
        # 使用滚动区域包装
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        
        # 创建面板内容
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(15)
        
        # Excel文件选择组
        excel_group = self.create_excel_file_group()
        layout.addWidget(excel_group)
        
        # Excel数据显示组
        excel_data_group = self.create_excel_data_group()
        layout.addWidget(excel_data_group)
        
        # 参数输入组
        param_group = self.create_parameter_group()
        layout.addWidget(param_group)
        
        # 计算操作组
        calc_group = self.create_calculation_group()
        layout.addWidget(calc_group)
        
        # 结果显示组
        result_group = self.create_hotspot_result_group()
        layout.addWidget(result_group)
        
        scroll_area.setWidget(panel)
        return scroll_area
    
    def create_hotspot_diff_tab(self):
        """热点差值标签页"""
        # 使用滚动区域包装
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        
        # 创建面板内容
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(15)
        
        # ANSYS路径配置组
        ansys_config_group = self.create_ansys_config_group()
        layout.addWidget(ansys_config_group)
        
        # 文件配置组
        file_config_group = self.create_file_config_group()
        layout.addWidget(file_config_group)
        
        # 输出配置组
        output_config_group = self.create_output_config_group()
        layout.addWidget(output_config_group)
        
        # 执行操作组
        execute_group = self.create_execute_group()
        layout.addWidget(execute_group)
        
        # 输出日志组
        log_group = self.create_log_group()
        layout.addWidget(log_group)
        
        scroll_area.setWidget(panel)
        return scroll_area
    
    def create_hotspot_auto_recognition_tab(self):
        """热点识别标签页"""
        # 创建热点自动识别控件
        self.hotspot_auto_widget = HotspotAutoRecognitionWidget()
        
        return self.hotspot_auto_widget
    
    def create_ansys_viewer_tab(self):
        """结果查看标签页"""
        # 使用滚动区域包装
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        
        # 创建面板内容
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(15)
        
        # 文件操作组
        file_group = self.create_file_group()
        layout.addWidget(file_group)
        
        # 结果选择组
        result_group = self.create_result_group()
        layout.addWidget(result_group)
        
        # 显示选项组
        display_group = self.create_display_group()
        layout.addWidget(display_group)
        
        # 操作按钮组
        action_group = self.create_action_group()
        layout.addWidget(action_group)
        
        # 信息显示组
        info_group = self.create_info_group()
        layout.addWidget(info_group)
        
        # 添加弹性空间
        layout.addStretch()
        
        scroll_area.setWidget(panel)
        return scroll_area
    
    def create_excel_file_group(self):
        """Excel文件选择组"""
        group = QGroupBox("📁导入文件")
        layout = QVBoxLayout(group)
        layout.setSpacing(10)
        
        # 文件路径选择
        file_layout = QHBoxLayout()
        
        self.excel_file_path_edit = QLineEdit()
        self.excel_file_path_edit.setPlaceholderText("请选择Excel文件")
        file_layout.addWidget(self.excel_file_path_edit)
        
        self.excel_browse_button = QPushButton("🔍浏览")
        self.excel_browse_button.setToolTip("浏览并选择Excel文件")
        file_layout.addWidget(self.excel_browse_button)
        
        layout.addLayout(file_layout)
        
        # 读取数据按钮
        self.load_excel_button = QPushButton("📁读取数据")
        self.load_excel_button.setToolTip("读取Excel文件数据")
        layout.addWidget(self.load_excel_button)
        
        return group
    
    def create_ansys_config_group(self):
        """创建ANSYS配置组"""
        group = QGroupBox("ANSYS配置")
        layout = QGridLayout(group)
        layout.setSpacing(10)
        
        # ANSYS可执行文件路径
        layout.addWidget(QLabel("ANSYS路径:"), 0, 0)
        self.ansys_path_edit = QLineEdit()
        self.ansys_path_edit.setText("D:\\software\\ANSYS Inc\\v221\\ansys\\bin\\winx64\\ansys2022R1.exe")
        layout.addWidget(self.ansys_path_edit, 0, 1)
        self.ansys_path_browse_button = QPushButton("📂浏览")
        self.ansys_path_browse_button.setToolTip("浏览并选择ANSYS可执行文件")
        layout.addWidget(self.ansys_path_browse_button, 0, 2)
        
        # APDL路径
        layout.addWidget(QLabel("APDL路径:"), 1, 0)
        self.apdl_path_edit = QLineEdit()
        self.apdl_path_edit.setText("D:\\software\\ANSYS Inc\\v221\\ansys\\apdl\\")
        layout.addWidget(self.apdl_path_edit, 1, 1)
        self.apdl_path_browse_button = QPushButton("📂浏览")
        self.apdl_path_browse_button.setToolTip("浏览并选择APDL文件夹路径")
        layout.addWidget(self.apdl_path_browse_button, 1, 2)
        
        # 工作目录
        layout.addWidget(QLabel("工作目录:"), 2, 0)
        self.work_dir_edit = QLineEdit()
        self.work_dir_edit.setText("D:\\XMH_PROJECT\\PythonProject\\YJNY\\result\\")
        layout.addWidget(self.work_dir_edit, 2, 1)
        self.work_dir_browse_button = QPushButton("📂浏览")
        self.work_dir_browse_button.setToolTip("请选择工作目录")
        layout.addWidget(self.work_dir_browse_button, 2, 2)
        
        return group
    
    def create_file_config_group(self):
        """创建文件配置组"""
        group = QGroupBox("文件配置")
        layout = QGridLayout(group)
        layout.setSpacing(10)
        
        # DB文件名
        layout.addWidget(QLabel("DB文件名:"), 0, 0)
        self.db_file_edit = QLineEdit()
        # self.db_file_edit.setText("20250807")
        self.db_file_edit.setPlaceholderText("请浏览.db 文件")
        layout.addWidget(self.db_file_edit, 0, 1)
        self.db_file_browse_button = QPushButton("📂浏览")
        self.db_file_browse_button.setToolTip("请选择DB文件")
        layout.addWidget(self.db_file_browse_button, 0, 2)
        
        # RST文件1 (Wymin)
        layout.addWidget(QLabel("RST文件1:"), 1, 0)
        self.rst_file1_edit = QLineEdit()
        # self.rst_file1_edit.setText("Wymin")
        self.rst_file1_edit.setPlaceholderText("请浏览.rst 文件(wx/wymin.rst)")
        layout.addWidget(self.rst_file1_edit, 1, 1)
        self.rst_file1_browse_button = QPushButton("📂浏览")
        self.rst_file1_browse_button.setToolTip("请浏览.rst 文件(wx/wymin.rst)")
        layout.addWidget(self.rst_file1_browse_button, 1, 2)
        
        # RST文件2 (Wymax)
        layout.addWidget(QLabel("RST文件2:"), 2, 0)
        self.rst_file2_edit = QLineEdit()
        # self.rst_file2_edit.setText("Wymax")
        self.rst_file2_edit.setPlaceholderText("请浏览.rst 文件(wx/wymax.rst)")
        layout.addWidget(self.rst_file2_edit, 2, 1)
        self.rst_file2_browse_button = QPushButton("📂浏览")
        self.rst_file2_browse_button.setToolTip("请浏览.rst 文件(wx/wymax.rst)")
        layout.addWidget(self.rst_file2_browse_button, 2, 2)
        
        return group
    
    def create_output_config_group(self):
        """创建输出配置组"""
        group = QGroupBox("输出配置")
        layout = QGridLayout(group)
        layout.setSpacing(10)
        
        # 输出RST文件名
        layout.addWidget(QLabel("输出文件名:"), 0, 0)
        self.output_rst_edit = QLineEdit()
        # self.output_rst_edit.setText("diffresult")
        self.output_rst_edit.setPlaceholderText("请填写输出文件名称")
        layout.addWidget(self.output_rst_edit, 0, 1)
        
        return group
    
    def create_execute_group(self):
        """创建执行操作组"""
        group = QGroupBox("执行操作")
        layout = QVBoxLayout(group)
        layout.setSpacing(10)
        
        # 生成APDL命令按钮
        self.generate_apdl_button = QPushButton("⚙️生成APDL命令")
        self.generate_apdl_button.setToolTip("生成APDL命令")
        layout.addWidget(self.generate_apdl_button)
        
        # 执行ANSYS差值计算按钮
        self.execute_diff_button = QPushButton("🚀执行差值计算")
        self.execute_diff_button.setToolTip("执行ANSYS差值计算")    
        layout.addWidget(self.execute_diff_button)
        
        # 保存配置按钮
        self.save_diff_config_button = QPushButton("💾保存配置")
        self.save_diff_config_button.setToolTip("保存当前差值计算配置")
        layout.addWidget(self.save_diff_config_button)
        
        return group
    
    def create_log_group(self):
        """创建日志显示组"""
        group = QGroupBox("执行日志")
        layout = QVBoxLayout(group)
        
        self.diff_log_text = QTextEdit()
        self.diff_log_text.setReadOnly(True)
        # self.diff_log_text.setMaximumHeight(200)
        
        layout.addWidget(self.diff_log_text)
        return group
    
    def create_excel_data_group(self):
        """创建Excel数据显示组"""
        group = QGroupBox("🔢参数识别")
        layout = QVBoxLayout(group)
        
        self.excel_data_text = QTextEdit()
        self.excel_data_text.setReadOnly(True)
        self.excel_data_text.setPlainText("请先选择并读取数据文件")
        
        layout.addWidget(self.excel_data_text)
        return group
    
    def create_parameter_group(self):
        """创建参数条件组"""
        group = QGroupBox("​⚙️参数条件")
        layout = QGridLayout(group)
        layout.setSpacing(10)
        
        # 位置输入
        layout.addWidget(QLabel("📍位置（多个用逗号分隔）:"), 0, 0)
        self.position_edit = QLineEdit()
        self.position_edit.setPlaceholderText("例如: 90, 100, 125")
        layout.addWidget(self.position_edit, 0, 1)
        
        # 安全系数输入
        layout.addWidget(QLabel("🛡️安全系数:"), 1, 0)
        self.safety_factor_edit = QLineEdit()
        self.safety_factor_edit.setPlaceholderText("例如: 1.25")
        layout.addWidget(self.safety_factor_edit, 1, 1)
        
        return group
    
    def create_calculation_group(self):
        """创建计算操作组"""
        group = QGroupBox("🖱️计算操作")
        layout = QVBoxLayout(group)
        layout.setSpacing(10)
        
        # 计算按钮
        self.calculate_button = QPushButton("🚀开始计算")
        self.calculate_button.setToolTip("开始计算")
        layout.addWidget(self.calculate_button)
        
        # 保存配置按钮
        self.save_hotspot_config_button = QPushButton("💾保存配置")
        self.save_hotspot_config_button.setToolTip("保存当前配置")
        layout.addWidget(self.save_hotspot_config_button)
        
        return group
    
    def create_hotspot_result_group(self):
        """创建热点结果显示组"""
        group = QGroupBox("📊计算结果")
        layout = QVBoxLayout(group)
        
        self.hotspot_result_text = QTextEdit()
        self.hotspot_result_text.setReadOnly(True)
        
        layout.addWidget(self.hotspot_result_text)
        return group
    
    
    def create_file_group(self):
        """创建文件操作组"""
        group = QGroupBox("文件操作")
        layout = QVBoxLayout(group)
        layout.setSpacing(10)
                
        self.btn_open_rst = QPushButton("📁打开结果文件 (.rst)")
        self.btn_open_rst.setToolTip("请浏览.rst 文件")

        self.btn_open_cdb = QPushButton("​🗃️打开档案文件 (.cdb)")
        self.btn_open_cdb.setToolTip("请浏览.cdb 文件")

        layout.addWidget(self.btn_open_rst)
        layout.addWidget(self.btn_open_cdb)
        
        # 文件信息
        self.file_info = QLabel("未加载文件")
        self.file_info.setWordWrap(True)
        layout.addWidget(self.file_info)
        
        return group
    
    def create_result_group(self):
        """创建结果选择组"""
        group = QGroupBox("结果选择")
        layout = QGridLayout(group)
        layout.setSpacing(10)
        
        # 结果类型
        layout.addWidget(QLabel("结果类型:"), 0, 0)
        self.combo_result_type = QComboBox()
        # 添加更多结果类型选项
        self.combo_result_type.addItems([
            "网格", "节点位移", "节点应力", "单元应力", 
            "节点温度", "弹性应变", "热应变"
        ])
        layout.addWidget(self.combo_result_type, 0, 1)
        
        # 分量
        layout.addWidget(QLabel("分量:"), 1, 0)
        self.combo_component = QComboBox()
        self.combo_component.addItems([
            "SEQV", "X", "Y", "Z", "XY", "YZ", "XZ", 
            "1", "2", "3", "NORM", "总量", "von Mises等效值"
        ])
        layout.addWidget(self.combo_component, 1, 1)
        
        # 步数
        layout.addWidget(QLabel("步数:"), 2, 0)
        self.spin_step = QSpinBox()
        self.spin_step.setMinimum(0)
        self.spin_step.setMaximum(100)
        layout.addWidget(self.spin_step, 2, 1)
        
        # 绘制结果按钮
        self.btn_plot_result = QPushButton("🔄绘制结果")
        self.btn_plot_result.setToolTip("绘制当前选择的结果")
        layout.addWidget(self.btn_plot_result, 3, 0, 1, 2)
        
        # 添加快捷绘图按钮
        quick_plot_layout = QHBoxLayout()
        
        self.btn_plot_stress = QPushButton("⚡绘制应力")
        self.btn_plot_stress.setToolTip("绘制应力结果")
        self.btn_plot_stress.clicked.connect(self.plot_stress_with_info)
        quick_plot_layout.addWidget(self.btn_plot_stress)
        
        self.btn_plot_displacement = QPushButton("↗️绘制位移")
        self.btn_plot_displacement.setToolTip("绘制位移结果")
        self.btn_plot_displacement.clicked.connect(self.plot_displacement_with_info)
        quick_plot_layout.addWidget(self.btn_plot_displacement)
        
        layout.addLayout(quick_plot_layout, 4, 0, 1, 2)
        
        return group

    
    def create_display_group(self):
        """创建显示选项组"""
        group = QGroupBox("显示选项")
        layout = QVBoxLayout(group)
        layout.setSpacing(10)
        
        # 显示选项
        self.check_show_edges = QCheckBox("🔲显示边线")
        self.check_show_edges.setChecked(True)
        
        self.check_show_displacement = QCheckBox("🌀显示位移")
        
        layout.addWidget(self.check_show_edges)
        layout.addWidget(self.check_show_displacement)
        
        # 位移缩放因子
        disp_layout = QHBoxLayout()
        disp_layout.addWidget(QLabel("位移缩放:"))
        self.spin_displacement_factor = QSpinBox()
        self.spin_displacement_factor.setMinimum(1)
        self.spin_displacement_factor.setMaximum(1000)
        self.spin_displacement_factor.setValue(100)
        disp_layout.addWidget(self.spin_displacement_factor)
        layout.addLayout(disp_layout)
        
        # 背景颜色
        bg_layout = QHBoxLayout()
        bg_layout.addWidget(QLabel("背景:"))
        self.combo_background = QComboBox()
        self.combo_background.addItems(["白色", "黑色", "灰色", "蓝色"])
        bg_layout.addWidget(self.combo_background)
        layout.addLayout(bg_layout)
        
        return group
    
    def create_action_group(self):
        """创建操作按钮组"""
        group = QGroupBox("操作")
        layout = QVBoxLayout(group)
        layout.setSpacing(10)
        
        # 视图操作
        view_layout = QHBoxLayout()
        
        self.btn_screenshot = QPushButton("📸截图")
        self.btn_screenshot.setToolTip("截图当前视图")

        view_layout.addWidget(self.btn_screenshot)
        layout.addLayout(view_layout)
        
        return group
    
    def create_info_group(self):
        """创建信息显示组"""
        group = QGroupBox("信息")
        layout = QVBoxLayout(group)
        
        self.info_text = QTextEdit()
        self.info_text.setMaximumHeight(150)
        self.info_text.setReadOnly(True)
        
        self.info_text.setPlainText("ℹ️请加载ANSYS结果文件或示例数据")
        
        layout.addWidget(self.info_text)
        
        return group
    
    def create_right_panel(self):
        """创建右侧3D视图面板"""
        # 创建容器
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # 创建3D视图
        self.pyvista_widget = PyVistaViewerWidget()
        self.pyvista_widget.setMinimumSize(800, 600)
        layout.addWidget(self.pyvista_widget)
        
        return container
    
    
    def create_menu_bar(self):
        """创建菜单栏"""
        menubar = self.menuBar()
        
        # 文件菜单
        file_menu = menubar.addMenu("文件(&F)")
        
        open_rst_action = file_menu.addAction("打开结果文件 (.rst)")
        open_rst_action.setShortcut("Ctrl+O")
        
        open_cdb_action = file_menu.addAction("打开档案文件 (.cdb)")
        open_cdb_action.setShortcut("Ctrl+Shift+O")
        
        # 添加导入Excel数据的操作
        import_excel_action = file_menu.addAction("导入Excel数据") 
        
        file_menu.addSeparator()
        
        load_example_action = file_menu.addAction("加载示例数据")
        
        file_menu.addSeparator()
        
        export_action = file_menu.addAction("导出...")
        
        file_menu.addSeparator()
        
        exit_action = file_menu.addAction("退出")
        
        # 视图菜单
        view_menu = menubar.addMenu("视图(&V)")
        
        reset_camera_action = view_menu.addAction("重置相机")
        
        screenshot_action = view_menu.addAction("截图")
        
        # 帮助菜单
        help_menu = menubar.addMenu("帮助(&H)")
        
        about_action = help_menu.addAction("关于")
        
    def create_status_bar(self):
        """创建状态栏"""
        status_bar = self.statusBar()
        
        # 文件状态
        self.status_file = QLabel("未加载文件")
        status_bar.addWidget(self.status_file)
        
        # 分隔符
        status_bar.addPermanentWidget(QLabel(" | "))
        
        # 新增：热点识别状态
        self.status_hotspot = QLabel("热点识别: 未启动")
        status_bar.addPermanentWidget(self.status_hotspot)
    
        # 网格信息
        self.status_mesh = QLabel("网格: 0 节点, 0 单元")
        status_bar.addPermanentWidget(self.status_mesh)
        
        # 分隔符
        status_bar.addPermanentWidget(QLabel(" | "))
        
        # 进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setMaximumWidth(200)
        status_bar.addPermanentWidget(self.progress_bar)
    
    def update_hotspot_status(self, message):
        """更新热点识别状态"""
        if hasattr(self, 'status_hotspot'):
            self.status_hotspot.setText(f"热点识别: {message}")
            
    def setup_connections(self):
        """设置信号连接"""
        # ANSYS查看器连接
        self.btn_open_rst.clicked.connect(self.open_rst_file)
        self.btn_open_cdb.clicked.connect(self.open_cdb_file)
        # self.btn_load_example.clicked.connect(self.load_example)
        
        # 结果选择
        self.combo_result_type.currentTextChanged.connect(self.on_result_type_changed)
        self.combo_component.currentTextChanged.connect(self.on_component_changed)
        self.spin_step.valueChanged.connect(self.on_step_changed)
        self.btn_plot_result.clicked.connect(self.plot_result)
        
        # 显示选项
        self.check_show_edges.toggled.connect(self.on_display_option_changed)
        self.check_show_displacement.toggled.connect(self.on_display_option_changed)
        self.spin_displacement_factor.valueChanged.connect(self.on_display_option_changed)
        self.combo_background.currentTextChanged.connect(self.on_background_changed)
        
        # 视图操作
        # self.btn_reset_camera.clicked.connect(self.reset_camera)
        self.btn_screenshot.clicked.connect(self.take_screenshot)
            
        # 热点计算器连接
        self.excel_browse_button.clicked.connect(self.browse_excel_file)
        self.load_excel_button.clicked.connect(self.load_excel_data)
        self.calculate_button.clicked.connect(self.calculate_hotspot)
        self.save_hotspot_config_button.clicked.connect(self.save_hotspot_config)
        
        # 热点差值连接
        self.ansys_path_browse_button.clicked.connect(self.browse_ansys_path)
        self.apdl_path_browse_button.clicked.connect(self.browse_apdl_path)
        self.work_dir_browse_button.clicked.connect(self.browse_work_dir)
        self.db_file_browse_button.clicked.connect(self.browse_db_file)
        self.rst_file1_browse_button.clicked.connect(self.browse_rst_file1)
        self.rst_file2_browse_button.clicked.connect(self.browse_rst_file2)
        self.generate_apdl_button.clicked.connect(self.generate_apdl_commands)
        self.execute_diff_button.clicked.connect(self.execute_ansys_diff)
        self.save_diff_config_button.clicked.connect(self.save_diff_config)
        
        # 连接热点自动识别控件与PyVista控件 - 延迟设置
        QTimer.singleShot(100, self._setup_hotspot_widget_connection)

        # 监听标签页切换
        QTimer.singleShot(200, self._setup_tab_change_connection)
    
    def _setup_tab_change_connection(self):
        """设置标签页切换连接"""
        if hasattr(self, 'tab_widget'):
            self.tab_widget.currentChanged.connect(self._on_tab_changed)

    def _on_tab_changed(self, index):
        """标签页切换事件处理"""
        try:
            # 检查切换到的是否是热点识别标签页
            tab_text = self.tab_widget.tabText(index)
            if tab_text == "热点识别":
                # 自动获取热点计算数据
                if hasattr(self, 'hotspot_auto_widget'):
                    QTimer.singleShot(100, self.hotspot_auto_widget._get_hotspot_calculation_data)
                    # 更新工作目录显示
                    self._update_hotspot_widget_work_dir()
                    # 新增：自动刷新RST文件列表
                    QTimer.singleShot(200, self.hotspot_auto_widget._refresh_rst_files)

                    # 如果热点识别控件已经加载了文件，更新状态栏
                    QTimer.singleShot(300, self._sync_status_from_hotspot_widget)
            elif tab_text == "结果查看器":
                # 如果切换到结果查看器，同步其状态到状态栏
                QTimer.singleShot(100, self._sync_status_from_ansys_viewer)
        except Exception as e:
            print(f"标签页切换处理失败: {e}")
            
    def _sync_status_from_hotspot_widget(self):
        """从热点识别控件同步状态信息"""
        try:
            if hasattr(self, 'hotspot_auto_widget'):
                widget = self.hotspot_auto_widget

                # 如果热点识别控件有加载的文件，同步状态
                if (hasattr(widget, 'current_rst_file') and widget.current_rst_file and 
                    hasattr(widget, 'components') and widget.components):

                    # 同步文件信息
                    file_name = os.path.basename(widget.current_rst_file)
                    self.status_file.setText(f"文件: {file_name}")
                    if hasattr(self, 'file_info'):
                        self.file_info.setText(f"文件: {file_name}")

                    # 计算总的网格信息
                    total_points = 0
                    total_cells = 0
                    for comp_mesh in widget.components.values():
                        if comp_mesh is not None:
                            total_points += comp_mesh.n_points
                            total_cells += comp_mesh.n_cells

                    # 更新网格信息
                    self.status_mesh.setText(f"网格: {total_points} 节点, {total_cells} 单元")

                    # 同步热点识别状态
                    if hasattr(widget, 'components') and len(widget.components) > 0:
                        self.status_hotspot.setText(f"热点识别: 已加载 {len(widget.components)} 个组件")

        except Exception as e:
            print(f"同步热点识别控件状态失败: {e}")

    def _sync_status_from_ansys_viewer(self):
        """从ANSYS查看器同步状态信息"""
        try:
            if hasattr(self, 'viewer') and self.viewer.mesh is not None:
                # 更新网格信息
                n_points = self.viewer._get_mesh_n_points(self.viewer.mesh)
                n_cells = self.viewer._get_mesh_n_cells(self.viewer.mesh)
                self.status_mesh.setText(f"网格: {n_points} 节点, {n_cells} 单元")
        except Exception as e:
            print(f"同步ANSYS查看器状态失败: {e}")

    def _update_hotspot_widget_work_dir(self):
        """更新热点识别控件的工作目录显示"""
        try:
            if hasattr(self, 'hotspot_auto_widget') and hasattr(self, 'work_dir_edit'):
                work_dir = self.work_dir_edit.text().strip()
                if work_dir and hasattr(self.hotspot_auto_widget, 'work_dir_label'):
                    self.hotspot_auto_widget.work_dir_label.setText(work_dir)
                    # 新增：同时刷新RST文件列表
                    if os.path.exists(work_dir):
                        QTimer.singleShot(300, self.hotspot_auto_widget._refresh_rst_files)
        except Exception as e:
            print(f"更新工作目录显示失败: {e}")
    
    def _setup_hotspot_widget_connection(self):
        """延迟设置热点自动识别控件的连接"""
        if hasattr(self, 'hotspot_auto_widget') and hasattr(self, 'pyvista_widget'):
            # 设置PyVista控件的引用，使热点识别控件可以控制3D显示
            self.hotspot_auto_widget.set_pyvista_widget(self.pyvista_widget.plotter)
    
    # 事件处理方法
    def open_rst_file(self):
        """打开结果文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "打开ANSYS结果文件", "", "ANSYS Result Files (*.rst)"
        )
        if file_path:
            self.load_file(file_path)
    
    def open_cdb_file(self):
        """打开档案文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "打开ANSYS档案文件", "", "ANSYS Archive Files (*.cdb)"
        )
        if file_path:
            self.load_file(file_path)
    
    def load_example(self):
        """加载示例数据"""
        try:
            success = self.viewer.load_example()
            if success:
                self.update_ui_after_load()
                self.update_info_display("示例数据加载成功")
            else:
                QMessageBox.warning(self, "警告", "加载示例数据失败")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"加载示例数据时发生错误: {str(e)}")
    
    def load_file(self, file_path):
        """加载文件"""
        try:
            self.progress_bar.setVisible(True)
            self.progress_bar.setRange(0, 0)  # 不确定进度
            
            success = False
            if file_path.endswith('.rst'):
                success = self.viewer.load_result_file(file_path)
            elif file_path.endswith('.cdb'):
                success = self.viewer.load_archive_file(file_path)
            
            if success:
                self.update_ui_after_load()
                self.update_info_display(f"成功加载文件: {Path(file_path).name}")
                self.file_info.setText(f"文件: {Path(file_path).name}")
                self.status_file.setText(f"文件: {Path(file_path).name}")
            else:
                QMessageBox.warning(self, "警告", "加载文件失败")
                
        except Exception as e:
            QMessageBox.critical(self, "错误", f"加载文件时发生错误: {str(e)}")
        finally:
            self.progress_bar.setVisible(False)
    
    def update_ui_after_load(self):
        """加载文件后更新UI"""
        if self.viewer.mesh is not None:
            # 更新网格信息
            n_points = self.viewer._get_mesh_n_points(self.viewer.mesh)
            n_cells = self.viewer._get_mesh_n_cells(self.viewer.mesh)
            self.status_mesh.setText(f"网格: {n_points} 节点, {n_cells} 单元")
            
            # 显示网格
            self.pyvista_widget.display_mesh(self.viewer.mesh)
            
            # 更新结果类型选项
            if hasattr(self.viewer, 'available_results') and self.viewer.available_results:
                self.combo_result_type.clear()
                
                # 创建友好的结果类型映射
                friendly_names = {
                    "ENS": "节点应力",
                    "NSL": "节点位移", 
                    "ESL": "单元应力",
                    "EPT": "节点温度",
                    "ENF": "节点力",
                    "EEL": "弹性应变",
                    "ETH": "热应变"
                }
                
                # 添加网格选项
                self.combo_result_type.addItem("网格")
                
                # 添加可用的结果类型
                for result_type in self.viewer.available_results:
                    friendly_name = friendly_names.get(result_type, result_type)
                    self.combo_result_type.addItem(friendly_name)
    
    def plot_result(self):
        """绘制结果"""
        try:
            result_type = self.combo_result_type.currentText()
            component = self.combo_component.currentText()
            step = self.spin_step.value()
            
            # 映射界面显示的结果类型到ANSYS内部类型
            result_type_mapping = {
                "网格": "MESH",
                "节点位移": "NSL", 
                "节点应力": "ENS",
                "单元应力": "ESL",
                "节点温度": "EPT",
                "节点力": "ENF",
                "弹性应变": "EEL",
                "热应变": "ETH"
            }
            
            # 获取实际的结果类型
            actual_result_type = result_type_mapping.get(result_type, result_type)
            
            # 如果是网格显示，直接显示网格
            if actual_result_type == "MESH":
                if self.viewer.mesh is not None:
                    self.pyvista_widget.display_mesh(self.viewer.mesh)
                    self.update_info_display(f"显示网格")
                else:
                    QMessageBox.warning(self, "警告", "没有可用的网格数据")
                return
            
            # 使用带信息显示的绘图方法
            result_mesh = self.viewer.plot_result_with_plotter(
                plotter=self.pyvista_widget.plotter,
                result_type=actual_result_type,
                component=component,
                step=step,
                step_number=step + 1,  # 显示时从1开始
                substep_number=1,
                show_info=True,
                show_edges=self.check_show_edges.isChecked(),
                cmap='jet'
            )
            
            if result_mesh is not None:
                self.update_info_display(f"显示结果: {result_type} - {component} (步数: {step + 1})")
                
                # 更新网格信息
                n_points = self.viewer._get_mesh_n_points(result_mesh)
                n_cells = self.viewer._get_mesh_n_cells(result_mesh)
                self.status_mesh.setText(f"网格: {n_points} 节点, {n_cells} 单元")
                
            else:
                QMessageBox.warning(self, "警告", "无法绘制结果")
                
        except Exception as e:
            QMessageBox.critical(self, "错误", f"绘制结果时发生错误: {str(e)}")
            import traceback
            traceback.print_exc()
            
    def plot_stress_with_info(self):
        """绘制应力并显示信息 - 新增便捷方法"""
        try:
            step = self.spin_step.value()
            component = self.combo_component.currentText()
            
            # 使用带信息显示的应力绘图方法
            result_mesh = self.viewer.plot_result_with_plotter(
                plotter=self.pyvista_widget.plotter,
                result_type="ENS",  # 节点应力
                component=component,
                step=step,
                step_number=step + 1,
                substep_number=1,
                show_info=True,
                show_edges=self.check_show_edges.isChecked(),
                cmap='jet'
            )
            
            if result_mesh:
                self.update_info_display(f"已绘制载荷步{step + 1}的节点应力 ({component})")
            else:
                QMessageBox.warning(self, "警告", "无法绘制应力结果")
                
        except Exception as e:
            QMessageBox.critical(self, "错误", f"绘制应力时发生错误: {str(e)}")

    def plot_displacement_with_info(self):
        """绘制位移并显示信息 - 新增便捷方法"""
        try:
            step = self.spin_step.value()
            component = self.combo_component.currentText()
            
            # 使用带信息显示的位移绘图方法
            result_mesh = self.viewer.plot_result_with_plotter(
                plotter=self.pyvista_widget.plotter,
                result_type="NSL",  # 节点位移
                component=component,
                step=step,
                step_number=step + 1,
                substep_number=1,
                show_info=True,
                show_edges=self.check_show_edges.isChecked(),
                cmap='jet'
            )
            
            if result_mesh:
                self.update_info_display(f"已绘制载荷步{step + 1}的节点位移 ({component})")
            else:
                QMessageBox.warning(self, "警告", "无法绘制位移结果")
                
        except Exception as e:
            QMessageBox.critical(self, "错误", f"绘制位移时发生错误: {str(e)}")
    
    def on_result_type_changed(self, text):
        """结果类型改变"""
        # 根据结果类型更新分量选项
        self.combo_component.clear()
        
        if text in ["节点应力", "单元应力", "弹性应变", "热应变"]:
            # 应力/应变分量
            self.combo_component.addItems([
                "von Mises等效值", "X", "Y", "Z", "XY", "YZ", "XZ", 
                "1", "2", "3"
            ])
        elif text in ["节点位移"]:
            # 位移分量
            self.combo_component.addItems([
                "总量", "X", "Y", "Z"
            ])
        elif text in ["节点温度"]:
            # 温度（通常只有一个分量）
            self.combo_component.addItems(["温度"])
        else:
            # 默认分量
            self.combo_component.addItems([
                "SEQV", "X", "Y", "Z", "XY", "YZ", "XZ", 
                "1", "2", "3", "NORM"
            ])
    
    def on_component_changed(self, text):
        """分量改变"""
        pass
    
    def on_step_changed(self, value):
        """步数改变"""
        pass
    
    def on_display_option_changed(self):
        """显示选项改变"""
        pass
    
    def on_background_changed(self, text):
        """背景改变"""
        color_map = {
            "白色": (1, 1, 1),
            "黑色": (0, 0, 0),
            "灰色": (0.5, 0.5, 0.5),
            "蓝色": (0.2, 0.2, 0.8)
        }
        if text in color_map:
            self.pyvista_widget.set_background_color(color_map[text])
    
    def reset_camera(self):
        """重置相机"""
        self.pyvista_widget.reset_camera()
    
    def take_screenshot(self):
        """截图"""
        file_path, _ = QFileDialog.getSaveFileName(
            self, "保存截图", "screenshot.png", "图像文件 (*.png *.jpg *.jpeg)"
        )
        if file_path:
            self.pyvista_widget.take_screenshot(file_path)
            self.update_info_display(f"截图保存至: {file_path}")
    
    def update_info_display(self, message):
        """更新信息显示"""
        self.info_text.append(f"[{QApplication.instance().applicationName()}] {message}")
        # 滚动到底部 - 使用 QTextEdit 的内置方法
        scrollbar = self.info_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
    
    # 热点计算器方法
    def browse_excel_file(self):
        """浏览选择Excel文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择Excel文件", "", "Excel Files (*.xlsx *.xls)"
        )
        if file_path:
            self.excel_file_path_edit.setText(file_path)
    
    def load_excel_data(self):
        """读取Excel文件中的指定单元格数据"""
        file_path = self.excel_file_path_edit.text()
        if not file_path or not os.path.exists(file_path):
            QMessageBox.warning(self, "警告", "请先选择有效的Excel文件！")
            return
        
        try:
            # 读取Excel文件
            df = pd.read_excel(file_path, header=None)
            
            # 读取指定单元格数据
            self.excel_data = {
                'cycle_number': df.iloc[0, 1],  # B1
                'acceleration_x': df.iloc[4, 1],  # B5
                'acceleration_y': df.iloc[4, 2],  # C5
                'angular_acceleration_x': df.iloc[4, 3],  # D5
                'angular_acceleration_y': df.iloc[4, 4],  # E5
                'angular_acceleration_z': df.iloc[4, 5],  # F5
            }
            
            # 显示读取的数据
            data_text = f"""读取的Excel数据：
Cycle Number: {self.excel_data['cycle_number']}
Acceleration x (m/s²): {self.excel_data['acceleration_x']}
Acceleration y (m/s²): {self.excel_data['acceleration_y']}
Angular acceleration x (rad/s²): {self.excel_data['angular_acceleration_x']}
Angular acceleration y (rad/s²): {self.excel_data['angular_acceleration_y']}
Angular acceleration z (rad/s²): {self.excel_data['angular_acceleration_z']}"""
            
            self.excel_data_text.setText(data_text)
            QMessageBox.information(self, "成功", "Excel数据读取成功！")
            
        except Exception as e:
            QMessageBox.critical(self, "错误", f"读取Excel文件失败：{str(e)}")
    
    def calculate_hotspot(self):
        """执行热点计算"""
        # 检查是否已读取Excel数据
        if not self.excel_data:
            QMessageBox.warning(self, "警告", "请先读取Excel数据！")
            return
        
        # 获取用户输入
        positions_text = self.position_edit.text().strip()
        safety_factor_text = self.safety_factor_edit.text().strip()
        
        if not positions_text or not safety_factor_text:
            QMessageBox.warning(self, "警告", "请输入位置和安全系数！")
            return
        
        try:
            # 解析位置（可以有多个，用逗号分隔）
            positions = [float(x.strip()) for x in positions_text.split(',')]
            safety_factor = float(safety_factor_text)
            
            results = []
            
            for position in positions:
                result = self.calculate_for_position(position, safety_factor)
                results.append(result)
            
            # 显示结果
            self.display_hotspot_results(results)
            
        except ValueError:
            QMessageBox.critical(self, "错误", "输入的数值格式不正确！")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"计算过程中发生错误：{str(e)}")
    
    def calculate_for_position(self, position, safety_factor):
        """为单个位置计算结果"""
        # 1. 计算等效疲劳载荷应力range
        cycle_number = self.excel_data['cycle_number']
        stress_range = (position**4 * 2000000 / cycle_number) ** 0.25 / safety_factor

        # 2. 计算焊缝单通道
        accelerations = [
            self.excel_data['acceleration_x'],
            self.excel_data['acceleration_y'],
            self.excel_data['angular_acceleration_x'],
            self.excel_data['angular_acceleration_y'],
            self.excel_data['angular_acceleration_z']
        ]
        
        acceleration_names = [
            'Acceleration x',
            'Acceleration y', 
            'Angular acceleration x',
            'Angular acceleration y',
            'Angular acceleration z'
        ]
        
        weld_channels = []
        for i, acc in enumerate(accelerations):
            if acc != 0:
                channel_value = 2 / acc * stress_range
            else:
                channel_value = float('inf')  # 处理除零情况
            weld_channels.append({
                'name': f"焊缝{position}单通道_{acceleration_names[i]}",
                'value': channel_value
            })
        
        # 3. 计算热点（焊缝单通道计算结果 * 0.8）
        hot_spots = []
        for i, channel in enumerate(weld_channels):
            if channel['value'] == float('inf'):
                hot_spot_value = float('inf')
            else:
                hot_spot_value = channel['value'] * 0.8
            hot_spots.append({
                'name': f"焊缝{position}热点_{acceleration_names[i]}",
                'value': hot_spot_value
            })
        
        return {
            'position': position,
            'stress_range': stress_range,
            'weld_channels': weld_channels,
            'hot_spots': hot_spots
        }
    
    def display_hotspot_results(self, results):
        """显示热点计算结果"""
        result_text = "================ 计算结果 ================\n\n"
        
        for i, result in enumerate(results, 1):
            position = result['position']
            result_text += f"【位置 {position} 的计算结果】\n"
            result_text += f"等效疲劳载荷应力range: {result['stress_range']:.6f}\n\n"
            
            result_text += "焊缝单通道计算结果:\n"
            for channel in result['weld_channels']:
                if channel['value'] == float('inf'):
                    result_text += f"  {channel['name']}: 无穷大 (除零错误)\n"
                else:
                    result_text += f"  {channel['name']}: {channel['value']:.6f}\n"
            
            result_text += f"\n热点计算结果:\n"
            for hot_spot in result['hot_spots']:
                if hot_spot['value'] == float('inf'):
                    result_text += f"  {hot_spot['name']}: 无穷大 (除零错误)\n"
                else:
                    result_text += f"  {hot_spot['name']}: {hot_spot['value']:.6f}\n"
            
            if i < len(results):
                result_text += "\n" + "="*50 + "\n\n"
        
        self.hotspot_result_text.setText(result_text)
    
    def save_hotspot_config(self):
        """保存热点计算器配置"""
        config = {
            'excel_file_path': self.excel_file_path_edit.text(),
            'positions': self.position_edit.text(),
            'safety_factor': self.safety_factor_edit.text(),
            'excel_data': self.excel_data,
            'last_results': self.hotspot_result_text.toPlainText()
        }
        
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            QMessageBox.information(self, "成功", "热点计算器配置保存成功！")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"保存配置失败：{str(e)}")
    
    def load_hotspot_config(self):
        """加载热点计算器配置"""
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                
                if hasattr(self, 'excel_file_path_edit'):
                    self.excel_file_path_edit.setText(config.get('excel_file_path', ''))
                    self.position_edit.setText(config.get('positions', ''))
                    self.safety_factor_edit.setText(config.get('safety_factor', ''))
                    self.excel_data = config.get('excel_data', {})
                    
                    # 如果有Excel数据，显示它
                    if self.excel_data:
                        data_text = f"""读取的Excel数据：
Cycle Number: {self.excel_data.get('cycle_number', 'N/A')}
Acceleration x (m/s²): {self.excel_data.get('acceleration_x', 'N/A')}
Acceleration y (m/s²): {self.excel_data.get('acceleration_y', 'N/A')}
Angular acceleration x (rad/s²): {self.excel_data.get('angular_acceleration_x', 'N/A')}
Angular acceleration y (rad/s²): {self.excel_data.get('angular_acceleration_y', 'N/A')}
Angular acceleration z (rad/s²): {self.excel_data.get('angular_acceleration_z', 'N/A')}"""
                        self.excel_data_text.setText(data_text)
                    
                    # 恢复上次的计算结果
                    if config.get('last_results'):
                        self.hotspot_result_text.setText(config.get('last_results'))
                
            except Exception as e:
                QMessageBox.warning(self, "警告", f"加载热点计算器配置失败：{str(e)}")
    
    # 热点差值相关方法
    def browse_ansys_path(self):
        """浏览选择ANSYS可执行文件路径"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择ANSYS可执行文件", "", "可执行文件 (*.exe)"
        )
        if file_path:
            self.ansys_path_edit.setText(file_path)
    
    def browse_apdl_path(self):
        """浏览选择APDL路径"""
        dir_path = QFileDialog.getExistingDirectory(self, "选择APDL路径")
        if dir_path:
            self.apdl_path_edit.setText(dir_path)
    
    def browse_work_dir(self):
        """浏览选择工作目录"""
        dir_path = QFileDialog.getExistingDirectory(self, "选择工作目录")
        if dir_path:
            self.work_dir_edit.setText(dir_path)
    
    def browse_db_file(self):
        """浏览选择DB文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择DB文件", self.work_dir_edit.text(), "DB文件 (*.db)"
        )
        if file_path:
            # 只保留文件名，不包含扩展名
            file_name = Path(file_path).stem
            self.db_file_edit.setText(file_name)
    
    def browse_rst_file1(self):
        """浏览选择第一个RST文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择第一个RST文件", self.work_dir_edit.text(), "RST文件 (*.rst)"
        )
        if file_path:
            # 只保留文件名，不包含扩展名
            file_name = Path(file_path).stem
            self.rst_file1_edit.setText(file_name)
    
    def browse_rst_file2(self):
        """浏览选择第二个RST文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择第二个RST文件", self.work_dir_edit.text(), "RST文件 (*.rst)"
        )
        if file_path:
            # 只保留文件名，不包含扩展名
            file_name = Path(file_path).stem
            self.rst_file2_edit.setText(file_name)
    
    def generate_apdl_commands(self):
        """生成APDL命令"""
        try:
            # 导入ansys_sub模块
            from src.core.ansys_sub import generate_apdl_input
            
            # 获取配置参数
            config = {
                'ansys_path': self.ansys_path_edit.text(),
                'apdl_path': self.apdl_path_edit.text(),
                'work_dir': self.work_dir_edit.text(),
                'db_file': self.db_file_edit.text(),
                'rst_file1': self.rst_file1_edit.text(),
                'rst_file2': self.rst_file2_edit.text(),
                'output_rst': self.output_rst_edit.text()
            }
            
            # 生成APDL输入文件内容
            apdl_content = generate_apdl_input(config)
            
            # 显示生成的命令
            self.diff_log_text.append("生成的APDL命令：")
            self.diff_log_text.append(apdl_content)
            self.diff_log_text.append("-" * 50)
            
            QMessageBox.information(self, "成功", "APDL命令已生成")
            
        except Exception as e:
            error_msg = f"生成APDL命令时发生错误: {str(e)}"
            self.diff_log_text.append(error_msg)
            QMessageBox.critical(self, "错误", error_msg)
    
    def execute_ansys_diff(self):
        """执行ANSYS差值计算"""
        try:
            # 导入ansys_sub模块
            from src.core.ansys_sub import execute_ansys_diff_calculation
            
            # 获取配置参数
            config = {
                'ansys_path': self.ansys_path_edit.text(),
                'apdl_path': self.apdl_path_edit.text(),
                'work_dir': self.work_dir_edit.text(),
                'db_file': self.db_file_edit.text(),
                'rst_file1': self.rst_file1_edit.text(),
                'rst_file2': self.rst_file2_edit.text(),
                'output_rst': self.output_rst_edit.text()
            }
            
            self.diff_log_text.append("开始执行ANSYS差值计算...")
            
            # 执行差值计算
            result = execute_ansys_diff_calculation(config)
            
            if result['success']:
                self.diff_log_text.append("差值计算执行成功！")
                self.diff_log_text.append(f"输出文件: {result.get('output_file', '未知')}")
                QMessageBox.information(self, "成功", "ANSYS差值计算执行完成")
            else:
                error_msg = f"差值计算执行失败: {result.get('error', '未知错误')}"
                self.diff_log_text.append(error_msg)
                QMessageBox.critical(self, "错误", error_msg)
                
        except Exception as e:
            error_msg = f"执行差值计算时发生错误: {str(e)}"
            self.diff_log_text.append(error_msg)
            QMessageBox.critical(self, "错误", error_msg)
    
    def save_diff_config(self):
        """保存热点差值配置"""
        config = {
            'ansys_path': self.ansys_path_edit.text(),
            'apdl_path': self.apdl_path_edit.text(),
            'work_dir': self.work_dir_edit.text(),
            'db_file': self.db_file_edit.text(),
            'rst_file1': self.rst_file1_edit.text(),
            'rst_file2': self.rst_file2_edit.text(),
            'output_rst': self.output_rst_edit.text()
        }
        
        try:
            config_file = "hotspot_diff_config.json"
            with open(config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=4)
            
            self.diff_log_text.append(f"配置已保存到: {config_file}")
            QMessageBox.information(self, "成功", "配置保存成功")
            
        except Exception as e:
            error_msg = f"保存配置时发生错误: {str(e)}"
            self.diff_log_text.append(error_msg)
            QMessageBox.critical(self, "错误", error_msg)
    
    def load_diff_config(self):
        """加载热点差值配置"""
        config_file = "hotspot_diff_config.json"
        if os.path.exists(config_file):
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                
                # 检查控件是否已创建
                if hasattr(self, 'ansys_path_edit'):
                    self.ansys_path_edit.setText(config.get('ansys_path', 'D:\\software\\ANSYS Inc\\v221\\ansys\\bin\\winx64\\ansys2022R1.exe'))
                    self.apdl_path_edit.setText(config.get('apdl_path', 'D:\\software\\ANSYS Inc\\v221\\ansys\\apdl\\'))
                    self.work_dir_edit.setText(config.get('work_dir', 'D:\\XMH_PROJECT\\PythonProject\\YJNY\\result\\'))
                    self.db_file_edit.setText(config.get('db_file', '20250807'))
                    self.rst_file1_edit.setText(config.get('rst_file1', 'Wymin'))
                    self.rst_file2_edit.setText(config.get('rst_file2', 'Wymax'))
                    self.output_rst_edit.setText(config.get('output_rst', 'diffresult'))
                
            except Exception as e:
                if hasattr(self, 'diff_log_text'):
                    self.diff_log_text.append(f"加载热点差值配置失败：{str(e)}")


# 兼容性别名
AnsysViewerMainWindow = MainWindow

