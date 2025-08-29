#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import numpy as np
import pyvista as pv
from typing import Optional, Dict, List, Any, Tuple
from pathlib import Path

# 导入数据修复工具
try:
    # 尝试绝对导入
    from src.utils.data_fixer import DataFixer
    
except ImportError as e:
    print(f"导入数据修复工具失败: {e}")
    # 创建一个简单的fallback
    class DataFixer:
        @staticmethod
        def fix_rst_file(file_path, output_path=None):
            return None
        
        @staticmethod
        def safe_int(value, base=10):
            """安全的int转换"""
            if isinstance(value, str):
                value = value.strip()
                if value.endswith('.'):
                    value = value[:-1]
                if '.' in value:
                    try:
                        return int(float(value))
                    except ValueError:
                        pass
                return int(value, base)
            else:
                return int(value)
        
        @staticmethod
        def create_data_patch():
            pass

# 尝试导入pymapdl-reader
HAS_PYMAPDL_READER = False
try:
    # 首先尝试导入已安装的ansys-mapdl-reader
    from ansys.mapdl.reader import examples
    from ansys.mapdl.reader.archive import Archive  
    from ansys.mapdl.reader.common import read_binary
    from ansys.mapdl.reader._version import __version__
    HAS_PYMAPDL_READER = True
    print(f"Successfully imported ansys.mapdl.reader version: {__version__}")
except ImportError as e:
    print(f"Failed to import installed ansys.mapdl.reader: {e}")
    # 尝试从本地路径导入
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'pymapdl-reader-main'))
        from ansys.mapdl.reader import examples
        from ansys.mapdl.reader.archive import Archive
        from ansys.mapdl.reader.common import read_binary
        from ansys.mapdl.reader._version import __version__
        HAS_PYMAPDL_READER = True
        print(f"Successfully imported ansys.mapdl.reader from local path, version: {__version__}")
    except ImportError as e2:
        print(f"Failed to import from local path: {e2}")
        print("Please ensure ansys-mapdl-reader is properly installed")
        # 定义一些占位符类和函数
        class Archive:
            def __init__(self, *args, **kwargs):
                raise ImportError("pymapdl-reader not available")
        
        def read_binary(*args, **kwargs):
            raise ImportError("pymapdl-reader not available")
        
        class examples:
            @staticmethod
            def download_pontoon():
                raise ImportError("pymapdl-reader not available")
            
            @staticmethod
            def download_corner_pipe():
                raise ImportError("pymapdl-reader not available")


class AnsysResultsViewer:
    """ANSYS结果查看器核心类"""
    
    def __init__(self):
        self.result_file = None
        self.archive_file = None
        self.mesh = None
        self.current_result_type = None
        self.current_step = 0
        self.available_results = []
        self.plotter = None
        self.result_data = {}
        # 添加信息显示相关属性
        self.info_text_actor = None
        self.current_step_number = 1
        self.current_substep_number = 1
    
    def plot_result_with_info(self, result_type: str, component: str = None, step: int = 0, 
                             step_number: int = 1, substep_number: int = 1):
        """绘制结果并显示左上角信息
        
        Args:
            result_type: 结果类型，如'ENS'、'NSL'等
            component: 分量，如'X'、'Y'、'Z'、'SEQV'等
            step: 时间步数（内部索引，从0开始）
            step_number: 显示的载荷步号（从1开始）
            substep_number: 显示的子步号（从1开始）
            
        Returns:
            PyVista mesh对象，如果失败返回None
        """
        try:
            # 更新当前步信息
            self.current_step = step
            self.current_step_number = step_number
            self.current_substep_number = substep_number
            
            # 获取结果数据
            result_data = self.get_result_data(result_type, component, step)
            if result_data is None:
                print(f"无法获取结果数据: {result_type}")
                return None
                
            # 获取网格
            mesh = self.get_mesh()
            if mesh is None:
                print("无法获取网格")
                return None
                
            # 创建带有标量的网格
            result_mesh = mesh.copy()
            
            # 添加标量数据
            scalar_name = f"{result_type}_{component}" if component else result_type
            result_mesh[scalar_name] = result_data
            
            # 设置当前结果类型
            self.current_result_type = result_type
            
            return result_mesh
            
        except Exception as e:
            print(f"绘制结果失败: {e}")
            return None
    
    def update_info_display(self, plotter, result_type="ENS", component="von Mises", 
                           scalars=None, step_number=None, substep_number=None):
        """更新左上角的信息显示
        
        Args:
            plotter: PyVista绘图器或自定义绘图器
            result_type: 结果类型
            component: 分量名称
            scalars: 标量数据
            step_number: 载荷步号
            substep_number: 子步号
        """
        if plotter is None:
            return
            
        try:
            # 移除之前的信息显示
            if hasattr(self, 'info_text_actor') and self.info_text_actor is not None:
                if hasattr(plotter, 'remove_actor'):
                    plotter.remove_actor(self.info_text_actor)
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
                
                # 使用传入的步数或默认值
                display_step = step_number if step_number is not None else self.current_step_number
                display_substep = substep_number if substep_number is not None else self.current_substep_number
                
                # 格式化信息文本
                info_lines = [
                    "NODAL SOLUTION",
                    f"STEP={display_step}",
                    f"SUB ={display_substep}",
                    f"TIME={display_substep}",
                    "",
                    f"{result_type} ({component})",
                    f"DMX ={max_value:.6f}",
                    f"SMN ={min_value:.6f}",
                    f"SMX ={max_value:.6f}",
                    f"AVG ={mean_value:.6f}"
                ]

                info_text = "\n".join(info_lines)

                # 添加文本到左上角
                if hasattr(plotter, 'add_text'):
                    self.info_text_actor = plotter.add_text(
                        info_text,
                        position='upper_left',
                        font_size=10,
                        color='black',
                        font='arial'
                    )
                else:
                    print("绘图器不支持添加文本功能")
            
        except Exception as e:
            print(f"更新信息显示异常: {e}")
            import traceback
            traceback.print_exc()
    
    def plot_result_with_plotter(self, plotter, result_type: str, component: str = None, 
                                step: int = 0, step_number: int = 1, substep_number: int = 1,
                                show_info: bool = True, **kwargs):
        """使用指定的绘图器绘制结果并显示信息
        
        Args:
            plotter: PyVista绘图器或自定义绘图器
            result_type: 结果类型
            component: 分量
            step: 时间步数
            step_number: 显示的载荷步号
            substep_number: 显示的子步号
            show_info: 是否显示左上角信息
            **kwargs: 其他绘图参数
        """
        try:
            # 获取结果网格
            result_mesh = self.plot_result_with_info(
                result_type, component, step, step_number, substep_number
            )
            
            if result_mesh is None:
                return None
            
            # 清除绘图器
            if hasattr(plotter, 'clear'):
                plotter.clear()
            
            # 设置默认绘图参数
            scalar_name = f"{result_type}_{component}" if component else result_type
            default_kwargs = {
                'scalars': scalar_name,
                'show_edges': True,
                'show_scalar_bar': True,
                'cmap': 'jet'
            }
            default_kwargs.update(kwargs)
            
            # 添加网格到绘图器
            if hasattr(plotter, 'add_mesh'):
                actor = plotter.add_mesh(result_mesh, **default_kwargs)
            else:
                print("绘图器不支持添加网格功能")
                return None
            
            # 显示坐标轴
            if hasattr(plotter, 'show_axes'):
                plotter.show_axes()
            
            # 重置相机
            if hasattr(plotter, 'reset_camera'):
                plotter.reset_camera()
            
            # 显示左上角信息
            if show_info:
                scalars = result_mesh[scalar_name]
                self.update_info_display(
                    plotter, result_type, component or "总量", 
                    scalars, step_number, substep_number
                )
            
            return result_mesh
            
        except Exception as e:
            print(f"绘制结果失败: {e}")
            import traceback
            traceback.print_exc()
            return None
        
    def plot_nodal_solution_with_info(self, step: int = 0, scalar: str = "NORM", 
                                     show_displacement: bool = True, 
                                     displacement_factor: float = 1.0,
                                     step_number: int = 1, substep_number: int = 1,
                                     plotter=None) -> pv.Plotter:
        """绘制节点解（位移）并显示信息"""
        if not self.result_file:
            print("没有加载结果文件")
            return None
        
        try:
            if plotter is None:
                plotter = pv.Plotter()
            
            # 使用内置的绘图方法
            self.result_file.plot_nodal_solution(
                step, 
                scalar=scalar,
                show_displacement=show_displacement,
                displacement_factor=displacement_factor,
                plotter=plotter
            )
            
            # 添加信息显示
            try:
                # 获取位移数据用于信息显示
                nnum, disp_data = self.result_file.nodal_solution(step)
                if scalar == "NORM" and len(disp_data.shape) > 1:
                    # 计算总位移
                    scalars = np.sqrt(np.sum(disp_data[:, :3]**2, axis=1))
                else:
                    scalars = disp_data[:, 0] if len(disp_data.shape) > 1 else disp_data
                
                self.update_info_display(
                    plotter, "NSL", scalar, scalars, step_number, substep_number
                )
            except Exception as e:
                print(f"添加信息显示失败: {e}")
            
            return plotter
            
        except Exception as e:
            print(f"绘制节点解失败: {e}")
            return None
    
    def plot_nodal_stress_with_info(self, step: int = 0, component: str = "SEQV",
                                   step_number: int = 1, substep_number: int = 1,
                                   plotter=None) -> pv.Plotter:
        """绘制节点应力并显示信息"""
        if not self.result_file:
            print("没有加载结果文件")
            return None
        
        try:
            if plotter is None:
                plotter = pv.Plotter()
            
            # 使用内置的绘图方法
            self.result_file.plot_nodal_stress(
                step,
                component,
                plotter=plotter
            )
            
            # 添加信息显示
            try:
                # 获取应力数据用于信息显示
                nnum, stress_data = self.result_file.nodal_stress(step)
                if component == "SEQV" and stress_data.shape[1] >= 6:
                    # 计算von Mises应力
                    scalars = self._calculate_equivalent_stress(stress_data)
                else:
                    # 使用第一个分量
                    scalars = stress_data[:, 0] if len(stress_data.shape) > 1 else stress_data
                
                self.update_info_display(
                    plotter, "ENS", component, scalars, step_number, substep_number
                )
            except Exception as e:
                print(f"添加信息显示失败: {e}")
            
            return plotter
            
        except Exception as e:
            print(f"绘制节点应力失败: {e}")
            return None
    
    def _get_mesh_n_points(self, mesh):
        """获取网格节点数（兼容不同版本）"""
        if hasattr(mesh, 'n_points'):
            return mesh.n_points
        elif hasattr(mesh, 'GetNumberOfPoints'):
            return mesh.GetNumberOfPoints()
        elif hasattr(mesh, 'number_of_points'):
            return mesh.number_of_points
        elif hasattr(mesh, 'nodes'):
            # ansys.mapdl.reader.mesh.Mesh对象
            return len(mesh.nodes) if mesh.nodes is not None else 0
        else:
            return 0
    
    def _get_mesh_n_cells(self, mesh):
        """获取网格单元数（兼容不同版本）"""
        if hasattr(mesh, 'n_cells'):
            return mesh.n_cells
        elif hasattr(mesh, 'GetNumberOfCells'):
            return mesh.GetNumberOfCells()
        elif hasattr(mesh, 'number_of_cells'):
            return mesh.number_of_cells
        elif hasattr(mesh, 'elements'):
            return len(mesh.elements) if mesh.elements is not None else 0
        else:
            return 0
    
    def _convert_to_pyvista_mesh(self, ansys_mesh):
        """将ANSYS mesh转换为PyVista mesh"""
        try:
            # 如果已经是PyVista mesh，直接返回
            if hasattr(ansys_mesh, 'n_points') and hasattr(ansys_mesh, 'n_cells'):
                return ansys_mesh
            
            # 如果有grid属性，使用它
            if hasattr(ansys_mesh, 'grid'):
                return ansys_mesh.grid
                
            # 否则返回原mesh
            return ansys_mesh
                
        except Exception as e:
            print(f"Warning: mesh转换失败: {e}")
            return ansys_mesh
        
    def load_result_file(self, file_path: str) -> bool:
        """加载ANSYS结果文件 (.rst)"""
        if not HAS_PYMAPDL_READER:
            print("pymapdl-reader not available, cannot load result file")
            return False
            
        try:
            file_path = Path(file_path)
            if not file_path.exists():
                raise FileNotFoundError(f"文件不存在: {file_path}")
            
            print(f"正在加载结果文件: {file_path}")
            
            # 读取结果文件，添加错误处理
            try:
                self.result_file = read_binary(str(file_path))
            except ValueError as ve:
                error_msg = str(ve)
                if "invalid literal for int()" in error_msg:
                                    
                    # 尝试修复文件
                    fixed_file = DataFixer.fix_rst_file(str(file_path))
                    if fixed_file:
                        try:
                            self.result_file = read_binary(str(fixed_file))
                        except Exception as fix_error:
                            return False
                    else:
                        return False
                else:
                    return False
            except Exception as e:
                return False
            
            # 获取可用结果类型
            self.available_results = self.result_file.available_results
            
            # 获取网格信息并转换为PyVista格式
            self.mesh = self.result_file.grid
            
            return True
            
        except Exception as e:
            print(f"✗ 加载结果文件失败: {e}")
            return False
    
    def load_archive_file(self, file_path: str) -> bool:
        """加载ANSYS档案文件 (.cdb)"""
        if not HAS_PYMAPDL_READER:
            return False
            
        try:
            file_path = Path(file_path)
            if not file_path.exists():
                raise FileNotFoundError(f"文件不存在: {file_path}")
            
            # 读取档案文件并获取网格
            self.archive_file = Archive(str(file_path))
            # 对于Archive对象，使用.grid属性获取PyVista兼容的网格
            self.mesh = self.archive_file.grid if hasattr(self.archive_file, 'grid') else self.archive_file.mesh
            
            return True
            
        except Exception as e:
            print(f"加载档案文件失败: {e}")
            return False
    
    def get_result_data(self, result_type: str, component: str = None, step: int = 0) -> Optional[np.ndarray]:
        """获取指定类型和步骤的结果数据"""
        if not self.result_file:
            return None
        
        try:
            self.log_debug(f"获取结果数据: 类型={result_type}, 分量={component}, 步数={step}")
            
            # 根据结果类型获取数据
            if result_type in ['EEL']:  # 弹性应变
                nnum, data = self.result_file.nodal_elastic_strain(step)
                self.log_debug(f"获取弹性应变数据，形状: {data.shape}")
                
            elif result_type in ['ENS']:  # 节点应力
                nnum, data = self.result_file.nodal_stress(step)
                self.log_debug(f"获取节点应力数据，形状: {data.shape}")
                
            elif result_type in ['NSL']:  # 节点位移
                nnum, data = self.result_file.nodal_solution(step)
                self.log_debug(f"获取节点位移数据，形状: {data.shape}")
                
            elif result_type in ['EPT']:  # 节点温度
                nnum, data = self.result_file.nodal_temperature(step)
                self.log_debug(f"获取节点温度数据，形状: {data.shape}")
                
            elif result_type in ['ETH']:  # 热应变
                nnum, data = self.result_file.nodal_thermal_strain(step)
                self.log_debug(f"获取热应变数据，形状: {data.shape}")
                
            elif result_type in ['ENF']:  # 节点力
                # 节点力可能不是所有文件都有，尝试获取
                try:
                    nnum, data = self.result_file.nodal_solution(step)
                    self.log_debug(f"获取节点力数据（使用位移替代），形状: {data.shape}")
                except:
                    self.log_debug(f"无法获取节点力数据，使用节点位移")
                    nnum, data = self.result_file.nodal_solution(step)
                    
            else:
                # 尝试使用通用方法
                self.log_debug(f"尝试使用通用方法获取结果类型: {result_type}")
                nnum, data = self.result_file.nodal_solution(step)
            
            # 确保data不为None
            if data is None:
                self.log_debug("获取的数据为None")
                return None
                
            # 处理分量选择
            if component and len(data.shape) > 1:
                self.log_debug(f"处理分量选择: {component}")
                
                # 创建分量映射
                if result_type in ['ENS', 'EEL', 'ETH']:  # 应力/应变
                    component_mapping = {
                        'X': 0, 'Y': 1, 'Z': 2,
                        'XY': 3, 'YZ': 4, 'XZ': 5,
                        'X方向': 0, 'Y方向': 1, 'Z方向': 2,
                        'XY平面': 3, 'YZ平面': 4, 'XZ平面': 5,
                        '1': 6, '2': 7, '3': 8,  # 主应力/应变
                        '主值1': 6, '主值2': 7, '主值3': 8,
                        'SEQV': -1, 'von Mises等效值': -1,
                        '强度': -1
                    }
                elif result_type in ['NSL']:  # 位移
                    component_mapping = {
                        'X': 0, 'Y': 1, 'Z': 2,
                        'X方向': 0, 'Y方向': 1, 'Z方向': 2,
                        'USUM': -1, '总位移': -1, '总量': -1
                    }
                else:
                    component_mapping = {
                        'X': 0, 'Y': 1, 'Z': 2,
                        '0': 0, '1': 1, '2': 2
                    }
                
                # 获取分量索引
                comp_idx = component_mapping.get(component)
                if comp_idx is not None:
                    if comp_idx == -1:  # 特殊处理
                        if result_type in ['ENS', 'EEL', 'ETH'] and (component in ['SEQV', 'von Mises等效值', '强度']):
                            # 计算von Mises等效值
                            scalars = self._calculate_equivalent_stress(data)
                            self.log_debug(f"计算等效应力/应变，结果形状: {scalars.shape}")
                        elif result_type == 'NSL' and component in ['USUM', '总位移', '总量']:
                            # 计算总位移
                            scalars = np.sqrt(np.sum(data[:, :3]**2, axis=1))
                            self.log_debug(f"计算总位移，结果形状: {scalars.shape}")
                        else:
                            scalars = data[:, 0] if data.shape[1] > 0 else data.flatten()
                    else:
                        # 检查索引是否有效
                        if comp_idx < data.shape[1]:
                            scalars = data[:, comp_idx]
                            self.log_debug(f"选择分量 {comp_idx}，结果形状: {scalars.shape}")
                        else:
                            self.log_debug(f"分量索引 {comp_idx} 超出范围，使用第一个分量")
                            scalars = data[:, 0]
                else:
                    self.log_debug(f"未找到分量映射，使用第一个分量")
                    scalars = data[:, 0] if len(data.shape) > 1 else data.flatten()
            else:
                if len(data.shape) > 1:
                    # 对于多维数据，使用第一个分量
                    scalars = data[:, 0]
                    self.log_debug(f"未指定分量，使用第一个分量，形状: {scalars.shape}")
                else:
                    scalars = data.flatten()
                    self.log_debug(f"一维数据，形状: {scalars.shape}")
            
            return scalars
                
        except Exception as e:
            self.log_debug(f"获取结果数据失败: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def log_debug(self, message):
        """记录调试信息"""
        print(f"[DEBUG] {message}")
    
    def _calculate_equivalent_stress(self, stress_data):
        """计算等效应力（von Mises）"""
        try:
            if stress_data.shape[1] >= 6:
                # 使用前6个分量计算von Mises应力
                sx, sy, sz, sxy, syz, sxz = stress_data[:, :6].T
                # von Mises应力公式
                vm_stress = np.sqrt(0.5 * ((sx - sy)**2 + (sy - sz)**2 + (sz - sx)**2 + 6*(sxy**2 + syz**2 + sxz**2)))
                return vm_stress
            else:
                # 如果数据不足，返回第一个分量
                return stress_data[:, 0]
        except Exception as e:
            print(f"计算等效应力失败: {e}")
            return stress_data[:, 0] if stress_data.shape[1] > 0 else np.zeros(stress_data.shape[0])
    
    def plot_mesh(self, show_edges: bool = True, color: str = "lightblue") -> pv.Plotter:
        """绘制网格"""
        if not self.mesh:
            print("没有可用的网格数据")
            return None
        
        try:
            plotter = pv.Plotter()
            plotter.add_mesh(self.mesh, show_edges=show_edges, color=color)
            plotter.show_axes()
            plotter.show_grid()
            return plotter
            
        except Exception as e:
            print(f"绘制网格失败: {e}")
            return None
    
    def plot_nodal_solution(self, step: int = 0, scalar: str = "NORM", 
                           show_displacement: bool = True, 
                           displacement_factor: float = 1.0) -> pv.Plotter:
        """绘制节点解（位移）"""
        if not self.result_file:
            print("没有加载结果文件")
            return None
        
        try:
            plotter = pv.Plotter()
            
            # 使用内置的绘图方法
            self.result_file.plot_nodal_solution(
                step, 
                scalar=scalar,
                show_displacement=show_displacement,
                displacement_factor=displacement_factor,
                plotter=plotter
            )
            
            return plotter
            
        except Exception as e:
            print(f"绘制节点解失败: {e}")
            return None
    
    def plot_nodal_stress(self, step: int = 0, component: str = "SEQV") -> pv.Plotter:
        """绘制节点应力"""
        if not self.result_file:
            print("没有加载结果文件")
            return None
        
        try:
            plotter = pv.Plotter()
            
            # 使用内置的绘图方法
            self.result_file.plot_nodal_stress(
                step,
                component,
                plotter=plotter
            )
            
            return plotter
            
        except Exception as e:
            print(f"绘制节点应力失败: {e}")
            return None
    
    def plot_element_stress(self, step: int = 0, component: str = "SEQV") -> pv.Plotter:
        """绘制单元应力"""
        if not self.result_file:
            print("没有加载结果文件")
            return None
        
        try:
            plotter = pv.Plotter()
            
            # 使用内置的绘图方法
            self.result_file.plot_element_stress(
                step,
                component,
                plotter=plotter
            )
            
            return plotter
            
        except Exception as e:
            print(f"绘制单元应力失败: {e}")
            return None
    
    def get_mesh(self):
        """获取网格数据"""
        return self.mesh if self.mesh is not None else None
    
    def plot_result(self, result_type: str, component: str = None, step: int = 0):
        """绘制结果
        
        Args:
            result_type: 结果类型，如'ENS'、'SEQV'等
            component: 分量，如'X'、'Y'、'Z'等
            step: 时间步数
            
        Returns:
            PyVista mesh对象，如果失败返回None
        """
        try:
            if not self.result_file:
                print("没有加载结果文件")
                return None
                
            # 获取结果数据
            result_data = self.get_result_data(result_type, component, step)
            if result_data is None:
                print(f"无法获取结果数据: {result_type}")
                return None
                
            # 获取网格
            mesh = self.get_mesh()
            if mesh is None:
                print("无法获取网格")
                return None
                
            # 创建带有标量的网格
            result_mesh = mesh.copy()
            
            # 添加标量数据
            scalar_name = f"{result_type}_{component}" if component else result_type
            result_mesh[scalar_name] = result_data
            
            # 设置当前结果类型
            self.current_result_type = result_type
            self.current_step = step
            
            return result_mesh
            
        except Exception as e:
            print(f"绘制结果失败: {e}")
            return None
    
    def export_data(self, output_path: str, data_type: str = "mesh") -> bool:
        """导出数据"""
        try:
            if data_type == "mesh" and self.mesh:
                self.mesh.save(output_path)
                return True
            else:
                print(f"不支持的导出类型: {data_type}")
                return False
                
        except Exception as e:
            print(f"导出数据失败: {e}")
            return False
    
    def close(self):
        """关闭查看器并清理资源"""
        if self.plotter:
            self.plotter.close()
        
        self.result_file = None
        self.archive_file = None
        self.mesh = None
        self.current_result_type = None
        self.current_step = 0
        self.available_results = []
        self.result_data = {}
    
    def load_example(self):
        """加载示例数据"""
        try:
            # 尝试加载pontoon示例
            example_viewer = AnsysExampleLoader.load_pontoon_example()
            if example_viewer:
                self.result_file = example_viewer.result_file
                self.mesh = example_viewer.mesh
                self.available_results = example_viewer.available_results
                print("✓ 成功加载pontoon示例数据")
                return True
            else:
                print("✗ 加载示例数据失败")
                return False
        except Exception as e:
            print(f"✗ 加载示例数据异常: {e}")
            return False


class AnsysExampleLoader:
    """ANSYS示例数据加载器"""
    
    @staticmethod
    def load_pontoon_example() -> AnsysResultsViewer:
        """加载pontoon示例"""
        if not HAS_PYMAPDL_READER:
            print("pymapdl-reader not available, cannot load pontoon example")
            return None
            
        try:
            viewer = AnsysResultsViewer()
            pontoon = examples.download_pontoon()
            viewer.result_file = pontoon
            viewer.mesh = pontoon.grid  # 使用.grid属性获取PyVista兼容的网格
            viewer.available_results = pontoon.available_results
            return viewer
        except Exception as e:
            print(f"加载pontoon示例失败: {e}")
            return None
    
    @staticmethod
    def load_corner_pipe_example() -> AnsysResultsViewer:
        """加载corner pipe示例"""
        if not HAS_PYMAPDL_READER:
            print("pymapdl-reader not available, cannot load corner pipe example")
            return None
            
        try:
            viewer = AnsysResultsViewer()
            corner_pipe = examples.download_corner_pipe()
            viewer.result_file = corner_pipe
            viewer.mesh = corner_pipe.grid 
            viewer.available_results = corner_pipe.available_results
            return viewer
        except Exception as e:
            print(f"加载corner pipe示例失败: {e}")
            return None
    
    @staticmethod
    def get_available_examples() -> List[str]:
        """获取可用的示例列表"""
        return [
            "pontoon",
            "corner_pipe"
        ]
