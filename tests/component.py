import sys
import os
import numpy as np
import pyvista as pv
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, 
                              QVBoxLayout, QHBoxLayout, QListWidget,
                              QPushButton, QLabel, QFileDialog)
from PySide6.QtCore import Qt
from pyvistaqt import QtInteractor
from ansys.mapdl import reader as pymapdl_reader

LAST_PATH_FILE = os.path.join(os.path.dirname(__file__), "last_rst_path.txt")

def get_last_rst_path():
    if os.path.exists(LAST_PATH_FILE):
        with open(LAST_PATH_FILE, "r", encoding="utf-8") as f:
            path = f.read().strip()
            if os.path.exists(path):
                return path
    return ""

def save_last_rst_path(path):
    with open(LAST_PATH_FILE, "w", encoding="utf-8") as f:
        f.write(path)

class ComponentViewer(QMainWindow):
    def __init__(self, result):
        super().__init__()
        self.result = result

        # 获取rst文件版本信息
        self.ansys_version = getattr(result, "version", None)
        version_str = f"（ANSYS版本: {self.ansys_version}）" if self.ansys_version else ""
        self.setWindowTitle(f"ANSYS组件与应力可视化工具 {version_str}")
        self.resize(1200, 800)
        
        # 主布局
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        
        # 左侧控制面板
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        
        # 组件列表
        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QListWidget.ExtendedSelection)  # 支持多选
        left_layout.addWidget(QLabel("组件列表"))
        left_layout.addWidget(self.list_widget)
        
        # 状态标签
        self.status_label = QLabel("就绪")
        left_layout.addWidget(self.status_label)
        # 显示版本信息
        if self.ansys_version:
            self.version_label = QLabel(f"RST文件版本: {self.ansys_version}")
        else:
            self.version_label = QLabel("RST文件版本: 未知")
        left_layout.addWidget(self.version_label)
        
        main_layout.addWidget(left_panel, stretch=1)
        
        # 右侧PyVista视图
        self.plotter = QtInteractor(self)
        main_layout.addWidget(self.plotter.interactor, stretch=3)
        
        # 初始化数据
        self._load_components()
        self._init_stress_data()
        self.list_widget.itemSelectionChanged.connect(self._show_stress)
        
    def _load_components(self):
        """从单元属性(Cell Data)和命名选择集(Named Selections)加载组件名称"""
        self.list_widget.clear()
        self.component_names = []
        self.component_sources = {}  # 记录每个component的来源

        # 1. Cell Data 组件
        element_data = self.result.grid.cell_data
        cell_components = [key for key in element_data.keys() if not key.startswith('ansys_')]
        if cell_components:
            self.list_widget.addItem("【单元属性组件】")
            for name in cell_components:
                self.list_widget.addItem(name)
                self.component_names.append(name)
                self.component_sources[name] = "cell"
        else:
            self.list_widget.addItem("【单元属性组件】无")

        # 2. Named Selections 组件
        named_components = []
        if hasattr(self.result, "named_selection") and self.result.named_selection:
            # named_selection: dict, key为名称，value为单元号或节点号数组
            self.list_widget.addItem("【命名选择集组件】")
            for name, indices in self.result.named_selection.items():
                self.list_widget.addItem(name)
                self.component_names.append(name)
                self.component_sources[name] = "named"
                named_components.append(name)
            if not named_components:
                self.list_widget.addItem("【命名选择集组件】无")
        else:
            self.list_widget.addItem("【命名选择集组件】无")

        if self.component_names:
            self.status_label.setText(f"加载 {len(self.component_names)} 个组件")
        else:
            self.list_widget.addItem("未找到组件数据")
            self.status_label.setText("未找到组件数据")

    def _init_stress_data(self):
        """初始化应力数据（兼容元组和数组格式）"""
        if hasattr(self.result, 'nodal_stress'):
            stress_data = self.result.nodal_stress(-1)  # 获取最后一步应力

            # 处理不同数据格式
            if isinstance(stress_data, tuple):
                # 假设元组中第一个元素是von Mises应力数组
                self.von_mises = np.array(stress_data[0])  
            elif isinstance(stress_data, np.ndarray):
                # 标准数组格式，取第一列
                self.von_mises = stress_data[:, 0]
            else:
                self.von_mises = None
                print(f"警告: 未知的应力数据格式 {type(stress_data)}")
        else:
            self.von_mises = None
            self.status_label.setText("警告: 结果文件中无应力数据")

    def _update_visualization(self):
        """根据选中组件显示单元"""
        selected_items = self.list_widget.selectedItems()
        if not selected_items or selected_items[0].text().startswith("未找到"):
            return
            
        comp_name = selected_items[0].text()
        element_mask = self.result.grid.cell_data[comp_name].astype(bool)
        
        self.plotter.clear()
        submesh = self.result.grid.extract_cells(element_mask)
        if submesh.n_cells > 0:
            # 显示组件时保持应力着色（如果已激活）
            if hasattr(self, '_show_stress_mode') and self._show_stress_mode:
                mesh_with_stress = self.result.grid.copy()
                mesh_with_stress["von_mises"] = self.von_mises
                stress_submesh = mesh_with_stress.extract_cells(element_mask)
                self.plotter.add_mesh(
                    stress_submesh,
                    scalars="von_mises",
                    cmap="jet",
                    show_edges=True
                )
            else:
                self.plotter.add_mesh(submesh, color='red', show_edges=True)
            
            self.status_label.setText(f"显示组件: {comp_name}")
            self.plotter.reset_camera()
        else:
            self.status_label.setText(f"组件 '{comp_name}' 无有效单元")

    def _show_stress(self):
        """显示选中组件的von Mises应力（支持多选，包含空网格检查，支持两种来源）"""
        if self.von_mises is None or len(self.von_mises) == 0:
            self.status_label.setText("错误: 无效的应力数据")
            return

        pv.global_theme.allow_empty_mesh = True

        try:
            mesh_with_stress = self.result.grid.copy()
            mesh_with_stress["von_mises"] = self.von_mises

            selected_items = self.list_widget.selectedItems()
            # 过滤掉分组标签和无数据项
            valid_items = [item for item in selected_items if item.text() in self.component_names]
            if valid_items:
                mask = np.zeros(mesh_with_stress.n_cells, dtype=bool)
                for item in valid_items:
                    comp_name = item.text()
                    source = self.component_sources.get(comp_name)
                    if source == "cell":
                        mask |= self.result.grid.cell_data[comp_name].astype(bool)
                    elif source == "named":
                        # named_selection: value为单元号或节点号
                        indices = self.result.named_selection[comp_name]
                        # 只支持单元选择（cell），如果是节点则需进一步判断
                        # 假设indices为单元号，需转换为cell的mask
                        cell_ids = np.array(indices, dtype=int)
                        # result.grid.cell_arrays['ansys_elem_num']为单元号
                        elem_nums = self.result.grid.cell_arrays.get('ansys_elem_num')
                        if elem_nums is not None:
                            mask |= np.isin(elem_nums, cell_ids)
                        else:
                            # 若无单元号数组，无法mask
                            pass
                submesh = mesh_with_stress.extract_cells(mask)
                display_text = f"显示组件: {', '.join(item.text() for item in valid_items)} 的von Mises应力"
            else:
                submesh = mesh_with_stress
                display_text = "显示全局von Mises应力"

            show_scalar_bar = submesh.n_points > 0

            self.plotter.clear()
            self.plotter.add_mesh(
                submesh,
                scalars="von_mises" if submesh.n_points > 0 else None,
                cmap="jet",
                show_edges=True,
                scalar_bar_args={'title': "von Mises Stress (Pa)"} if show_scalar_bar else None
            )
            self.status_label.setText(display_text)

        except Exception as e:
            self.status_label.setText(f"错误: {str(e)}")
            print(f"可视化错误: {e}")

def main():
    # 手动选择ANSYS结果文件
    app = QApplication(sys.argv)
    last_path = get_last_rst_path()
    file_dialog = QFileDialog()
    file_dialog.setWindowTitle("选择ANSYS .rst结果文件")
    file_dialog.setNameFilter("ANSYS RST Files (*.rst)")
    if last_path:
        file_dialog.setDirectory(os.path.dirname(last_path))
    if file_dialog.exec():
        selected_files = file_dialog.selectedFiles()
        if selected_files:
            rst_path = selected_files[0]
            save_last_rst_path(rst_path)
        else:
            print("未选择文件，程序退出。")
            return
    else:
        print("未选择文件，程序退出。")
        return

    # 加载ANSYS结果文件
    try:
        result = pymapdl_reader.read_binary(rst_path)
    except Exception as e:
        print(f"文件加载错误: {e}")
        return

    viewer = ComponentViewer(result)
    viewer.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()