# from ansys.mapdl.core import launch_mapdl
# mapdl = launch_mapdl()
# print(mapdl)

# from ansys.mapdl.core import launch_mapdl

# # 替换为你的 ANSYS 可执行文件的实际路径
# ansys_exec_path = r"D:\software\ANSYS Inc\v221\ansys\bin\winx64\ANSYS221.exe"
# mapdl = launch_mapdl(exec_file=ansys_exec_path)
# print(mapdl)

# from ansys.mapdl.core import launch_mapdl
# mapdl = launch_mapdl(port=50052)  # 尝试一个不同的端口号，如50055
# print(mapdl)

# from ansys.mapdl.core import Mapdl
# mapdl = Mapdl()
import sys
import numpy as np
import pyvista as pv
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, 
                               QVBoxLayout, QHBoxLayout, QListWidget,
                               QPushButton, QLabel, QMessageBox)
from pyvistaqt import QtInteractor
from ansys.mapdl import reader as pymapdl_reader
from ansys.mapdl.core import launch_mapdl, Mapdl

class ComponentViewer(QMainWindow):
    def __init__(self, result, components_info):
        super().__init__()
        self.result = result
        self.components_info = components_info  # 新增：保存组件信息
        self.setWindowTitle("ANSYS组件与应力可视化工具")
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
        self.list_widget.setSelectionMode(QListWidget.SingleSelection)
        self.list_widget.currentRowChanged.connect(self._update_visualization)
        left_layout.addWidget(QLabel("组件列表"))
        left_layout.addWidget(self.list_widget)
        
        # 应力显示按钮
        self.stress_btn = QPushButton("显示von Mises应力")
        self.stress_btn.clicked.connect(self._show_stress)
        left_layout.addWidget(self.stress_btn)
        
        # 状态标签
        self.status_label = QLabel("就绪")
        left_layout.addWidget(self.status_label)
        
        main_layout.addWidget(left_panel, stretch=1)
        
        # 右侧PyVista视图
        self.plotter = QtInteractor(self)
        main_layout.addWidget(self.plotter.interactor, stretch=3)
        
        # 初始化数据
        self._load_components()
        self._init_stress_data()
        
    def _load_components(self):
        """加载从 PyMAPDL 获取的组件信息"""
        self.component_data = {}
        if not self.components_info:
            self.list_widget.addItem("未找到组件数据")
            self.status_label.setText("未找到组件数据")
            return

        for name, data in self.components_info.items():
            comp_type = data['type']
            comp_ids = data['ids']
            
            if comp_type == 'ELEMENT':
                elem_nums = self.result.grid.cell_data['ansys_elem_num']
                element_mask = np.isin(elem_nums, comp_ids)
                if np.any(element_mask):
                    self.component_data[name] = ('elements', element_mask)
            
            elif comp_type == 'NODE':
                node_nums = self.result.grid.point_data['ansys_node_num']
                point_mask = np.isin(node_nums, comp_ids)
                submesh = self.result.grid.extract_cells_from_points(point_mask, adjacent_cells=False)
                if submesh.n_cells > 0:
                    original_cell_ids = submesh.cell_data['vtkOriginalCellIds']
                    full_mask = np.zeros(self.result.grid.n_cells, dtype=bool)
                    full_mask[original_cell_ids] = True
                    self.component_data[name] = ('nodes', full_mask)

        if self.component_data:
            for name in self.component_data.keys():
                self.list_widget.addItem(name)
            self.status_label.setText(f"加载 {len(self.component_data)} 个组件")
        else:
            self.list_widget.addItem("未找到有效组件")
            self.status_label.setText("未找到有效组件")

    def _init_stress_data(self):
        # 保持不变
        if hasattr(self.result, 'nodal_stress'):
            stress_data = self.result.nodal_stress(-1)
            if isinstance(stress_data, tuple):
                self.von_mises = stress_data[0].copy()
            elif isinstance(stress_data, np.ndarray) and stress_data.ndim == 2:
                self.von_mises = stress_data[:, 0].copy()
            else:
                self.von_mises = None
                print(f"警告: 未知的应力数据格式 {type(stress_data)}")
        else:
            self.von_mises = None
            self.status_label.setText("警告: 结果文件中无应力数据")
        
        if self.von_mises is not None and self.von_mises.shape[0] != self.result.grid.n_points:
            self.von_mises = None
            self.status_label.setText("警告: 应力数据维度不匹配节点数")

    def _update_visualization(self):
        # 保持不变
        selected_items = self.list_widget.selectedItems()
        if not selected_items or selected_items[0].text().startswith("未找到"):
            self.plotter.clear()
            return
            
        comp_name = selected_items[0].text()
        comp_type, element_mask = self.component_data.get(comp_name, (None, None))
        if element_mask is None:
            self.status_label.setText(f"错误: 无法获取组件 '{comp_name}' 的数据")
            return
            
        self.plotter.clear()
        submesh = self.result.grid.extract_cells(element_mask)
        
        if submesh.n_cells > 0:
            if hasattr(self, '_show_stress_mode') and self._show_stress_mode and self.von_mises is not None:
                submesh.point_data['von_mises'] = self.von_mises[submesh.point_data['vtkOriginalPointIds']]
                self.plotter.add_mesh(
                    submesh,
                    scalars="von_mises",
                    cmap="jet",
                    show_edges=True,
                    scalar_bar_args={'title': "von Mises Stress (Pa)"}
                )
            else:
                self.plotter.add_mesh(submesh, color='red', show_edges=True)
            
            self.status_label.setText(f"显示组件: {comp_name}")
            self.plotter.reset_camera()
        else:
            self.status_label.setText(f"组件 '{comp_name}' 无有效单元")

    def _show_stress(self):
        # 保持不变
        if self.von_mises is None or len(self.von_mises) == 0:
            self.status_label.setText("错误: 无效的应力数据")
            return
        
        pv.global_theme.allow_empty_mesh = True
        self._show_stress_mode = True
        
        selected_items = self.list_widget.selectedItems()
        if selected_items and not selected_items[0].text().startswith("未找到"):
            self._update_visualization()
        else:
            self.plotter.clear()
            mesh_with_stress = self.result.grid.copy()
            mesh_with_stress.point_data["von_mises"] = self.von_mises
            
            self.plotter.add_mesh(
                mesh_with_stress,
                scalars="von_mises",
                cmap="jet",
                show_edges=True,
                scalar_bar_args={'title': "von Mises Stress (Pa)"}
            )
            self.status_label.setText("显示全局von Mises应力")
            self.plotter.reset_camera()

def get_components_from_mapdl(rst_file_path):
    """
    通过已启动的 PyMAPDL 实例获取组件信息
    """
    try:
        # 连接到已手动启动的 MAPDL 实例（默认端口50052，可根据实际端口修改）
        mapdl = Mapdl(port=50052)
        # 加载结果文件
        mapdl.slashsolu()
        mapdl.set(fname=rst_file_path, file='rst')
        
        components = {}
        
        # 获取所有组件名称
        try:
            output = mapdl.cm('LIST', mute=True)
            lines = output.splitlines()
            comp_names = [line.split()[0] for line in lines if line.strip() and not line.startswith(' ')]
        except Exception:
            comp_names = []

        for name in comp_names:
            try:
                # 检查组件类型 (ELEMENTS, NODES)
                comp_type = mapdl.cm(name, 'STAT', mute=True).split()[-1]
                
                # 选择组件并获取其 ID
                mapdl.esel('S', 'CM', '', name) # 尝试选择单元
                eids = mapdl.get('ELEM', 'NUM', 'MAX', 'NUM', mute=True)
                if eids > 0:
                    ids = mapdl.get_array(parm='ELEM', item1='NUM', item2='ALL').flatten()
                    components[name] = {'type': 'ELEMENT', 'ids': ids}
                else:
                    mapdl.nsel('S', 'CM', '', name) # 如果不是单元，尝试选择节点
                    nids = mapdl.get('NODE', 'NUM', 'MAX', 'NUM', mute=True)
                    if nids > 0:
                        ids = mapdl.get_array(parm='NODE', item1='NUM', item2='ALL').flatten()
                        components[name] = {'type': 'NODE', 'ids': ids}
                    else:
                        print(f"警告: 组件 {name} 既非单元也非节点。")

            except Exception as e:
                print(f"获取组件 '{name}' 数据失败: {e}")
        
        mapdl.exit()
        return components

    except Exception as e:
        print(f"无法连接到 MAPDL: {e}")
        QMessageBox.critical(None, "PyMAPDL 错误", f"无法连接到 MAPDL: {e}\n请确保 ANSYS MAPDL 已手动启动并监听端口。")
        return {}

def main():
    file_path = r"D:\XMH_PROJECT\PythonProject\YJNY\testdata\result_output\15test\diffresult150.rst"
    
    # 1. 尝试使用 PyMAPDL 获取组件信息
    components_info = get_components_from_mapdl(file_path)
    
    # 2. 读取 ANSYS 结果文件
    try:
        result = pymapdl_reader.read_binary(file_path, load_mode='full')
    except Exception as e:
        QMessageBox.critical(None, "文件加载错误", f"无法加载文件：{file_path}\n错误信息：{e}")
        return
    
    # 3. 启动应用
    app = QApplication(sys.argv)
    viewer = ComponentViewer(result, components_info)
    viewer.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()