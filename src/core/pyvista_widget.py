#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sys
import numpy as np
import pyvista as pv
from PySide6.QtWidgets import QWidget, QVBoxLayout, QFrame
from PySide6.QtCore import Qt, Signal

# 设置PyVista主题
pv.set_plot_theme("default")

try:
    from pyvistaqt import QtInteractor
    PYVISTA_QT_AVAILABLE = True
except ImportError:
    print("Warning: pyvistaqt not available, using basic Qt integration")
    PYVISTA_QT_AVAILABLE = False


class PyVistaViewerWidget(QWidget):
    """PyVista 3D视图组件"""
    
    # 信号定义
    selection_changed = Signal(object)  # 选择改变信号
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        self.plotter = None
        self.mesh = None
        self.current_actors = []
        
        self.setup_ui()
        self.setup_plotter()
    
    def setup_ui(self):
        """设置UI"""
        layout = QVBoxLayout()
        layout.setContentsMargins(2, 2, 2, 2)
        
        # 创建框架
        self.frame = QFrame()
        self.frame.setFrameStyle(QFrame.StyledPanel)
        self.frame.setLineWidth(1)
        self.frame.setStyleSheet("""
        QFrame {
            background-color: #f8f9fa;
            border: 1px solid #dee2e6;
            border-radius: 4px;
        }
        """)
        
        # 创建布局
        self.frame_layout = QVBoxLayout()
        self.frame_layout.setContentsMargins(0, 0, 0, 0)
        self.frame.setLayout(self.frame_layout)
        
        layout.addWidget(self.frame)
        self.setLayout(layout)
    
    def setup_plotter(self):
        """设置PyVista绘图器"""
        try:
            if PYVISTA_QT_AVAILABLE:
                # 使用pyvistaqt的QtInteractor
                self.plotter = QtInteractor(self.frame)
                self.frame_layout.addWidget(self.plotter.interactor)
                
                # 设置背景
                self.plotter.set_background('white')
                
                # 添加坐标轴
                self.plotter.show_axes()
                
                print("PyVista QtInteractor初始化成功")
            else:
                # 使用基础的pyvista绘图器（离屏渲染）
                self.plotter = pv.Plotter(off_screen=True)
                
                # 设置背景
                self.plotter.set_background('white')
                
                # 添加坐标轴
                self.plotter.show_axes()
                
                print("PyVista基础绘图器初始化成功（离屏模式）")
                
        except Exception as e:
            print(f"初始化PyVista绘图器失败: {e}")
            self.plotter = None
    
    def clear_plot(self):
        """清除绘图"""
        if self.plotter:
            try:
                self.plotter.clear()
                self.current_actors = []
                if PYVISTA_QT_AVAILABLE:
                    self.plotter.render()
            except Exception as e:
                print(f"清除绘图失败: {e}")
    
    def add_mesh(self, mesh, **kwargs):
        """添加网格到绘图"""
        if not self.plotter:
            print("绘图器未初始化")
            return None
        
        try:
            # 设置默认参数
            default_kwargs = {
                'show_edges': True,
                'color': 'lightblue',
                'opacity': 1.0,
                'pickable': True
            }
            default_kwargs.update(kwargs)
            
            # 添加网格
            actor = self.plotter.add_mesh(mesh, **default_kwargs)
            self.current_actors.append(actor)
            
            # 调整视图
            self.plotter.reset_camera()
            
            if PYVISTA_QT_AVAILABLE:
                self.plotter.render()
            
            return actor
            
        except Exception as e:
            print(f"添加网格失败: {e}")
            return None
    
    def add_mesh_with_scalars(self, mesh, scalars, scalar_name="Result", **kwargs):
        """添加带标量的网格"""
        if not self.plotter:
            print("绘图器未初始化")
            return None
        
        try:
            # 将标量数据添加到网格
            if isinstance(scalars, np.ndarray):
                mesh[scalar_name] = scalars
            
            # 设置默认参数
            default_kwargs = {
                'scalars': scalar_name,
                'show_edges': False,
                'show_scalar_bar': True,
                'scalar_bar_args': {'title': scalar_name},
                'pickable': True
            }
            default_kwargs.update(kwargs)
            
            # 添加网格
            actor = self.plotter.add_mesh(mesh, **default_kwargs)
            self.current_actors.append(actor)
            
            # 调整视图
            self.plotter.reset_camera()
            
            if PYVISTA_QT_AVAILABLE:
                self.plotter.render()
            
            return actor
            
        except Exception as e:
            print(f"添加标量网格失败: {e}")
            return None
    
    def add_point_cloud(self, points, **kwargs):
        """添加点云"""
        if not self.plotter:
            print("绘图器未初始化")
            return None
        
        try:
            # 创建点云网格
            point_cloud = pv.PolyData(points)
            
            # 设置默认参数
            default_kwargs = {
                'color': 'red',
                'point_size': 5,
                'render_points_as_spheres': True
            }
            default_kwargs.update(kwargs)
            
            # 添加点云
            actor = self.plotter.add_mesh(point_cloud, **default_kwargs)
            self.current_actors.append(actor)
            
            if PYVISTA_QT_AVAILABLE:
                self.plotter.render()
            
            return actor
            
        except Exception as e:
            print(f"添加点云失败: {e}")
            return None
    
    def add_text(self, text, position='upper_left', **kwargs):
        """添加文本"""
        if not self.plotter:
            return None
        
        try:
            # 设置默认参数
            default_kwargs = {
                'font_size': 12,
                'color': 'black'
            }
            default_kwargs.update(kwargs)
            
            # 添加文本
            actor = self.plotter.add_text(text, position=position, **default_kwargs)
            self.current_actors.append(actor)
            
            if PYVISTA_QT_AVAILABLE:
                self.plotter.render()
            
            return actor
            
        except Exception as e:
            print(f"添加文本失败: {e}")
            return None
    
    def add_hotspot_point(self, hotspot_point, hotspot_coords, hotspot_stress, hotspot_number):
        """添加热点高亮显示"""
        try:
            # 高亮显示当前热点
            self.plotter.add_mesh(
                hotspot_point,
                color='red',
                point_size=20,
                render_points_as_spheres=True
            )

            # 添加热点标签
            self.plotter.add_point_labels(
                [hotspot_coords],
                [f"热点{hotspot_number}\n应力: {hotspot_stress:.2f}"],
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

        except Exception as e:
            print(f"添加热点显示时发生错误: {e}")

    def set_camera_position(self, position, focal_point, view_up):
        """设置相机位置"""
        try:
            self.plotter.camera.position = position
            self.plotter.camera.focal_point = focal_point
            self.plotter.camera.view_up = view_up
            self.plotter.reset_camera_clipping_range()
        except Exception as e:
            print(f"设置相机位置时发生错误: {e}")

    def reset_camera(self):
        """重置相机"""
        if self.plotter:
            try:
                self.plotter.reset_camera()
                if PYVISTA_QT_AVAILABLE:
                    self.plotter.render()
            except Exception as e:
                print(f"重置相机失败: {e}")
    
    def set_background(self, color):
        """设置背景颜色"""
        if self.plotter:
            try:
                self.plotter.set_background(color)
                if PYVISTA_QT_AVAILABLE:
                    self.plotter.render()
            except Exception as e:
                print(f"设置背景失败: {e}")
    def plot_stress_with_info(self):
        """绘制应力并显示信息"""
        step = self.spin_step.value()
        component = "SEQV"  # von Mises应力
        
        # 设置载荷步信息
        self.viewer.set_current_step(step, 1)
        
        # 绘制节点应力
        plotter = self.viewer.plot_nodal_stress(step - 1, component, self.pyvista_widget)
        if plotter:
            self.update_info_display(f"已绘制载荷步{step}的节点应力")
        
    def display_mesh(self, mesh, scalars=None, cmap='jet', show_edges=True, opacity=1.0):
        """显示网格"""
        try:
            # 清除当前显示
            self.plotter.clear()
            
            # 添加网格
            actor = self.plotter.add_mesh(
                mesh,
                scalars=scalars,
                cmap=cmap,
                show_edges=show_edges,
                opacity=opacity
            )
            
            # 添加标量条
            if scalars:
                self.plotter.add_scalar_bar(scalars, vertical=True)
            
            # 显示坐标轴
            self.plotter.show_axes()
            
            return actor
            
        except Exception as e:
            print(f"显示网格时发生错误: {e}")
            return None

    def display_mesh(self, mesh, **kwargs):
        """显示网格"""
        if mesh is None:
            print("网格为空")
            return None
        
        try:
            # 清除之前的绘图
            self.clear_plot()
            
            # 存储当前网格
            self.mesh = mesh
            
            # 检查网格是否包含标量数据
            has_scalars = len(mesh.array_names) > 0
            
            # 设置默认显示参数
            if has_scalars:
                # 优先选择结果数据进行显示
                scalar_name = None
                result_prefixes = ['ENS_', 'NSL_', 'EEL_', 'ETH_', 'EPT_', 'ENF_']
                
                for array_name in mesh.array_names:
                    for prefix in result_prefixes:
                        if array_name.startswith(prefix):
                            scalar_name = array_name
                            break
                    if scalar_name:
                        break
                
                # 如果没有找到结果数据，使用第一个标量数据
                if not scalar_name:
                    scalar_name = mesh.array_names[0]
                
                print(f"显示标量数据: {scalar_name}")
                default_kwargs = {
                    'scalars': scalar_name,
                    'show_edges': True,
                    'show_scalar_bar': True,
                    'scalar_bar_args': {
                        'title': scalar_name,
                        'vertical': True,
                        'position_x': 0.85,
                        'position_y': 0.1,
                        'width': 0.1,
                        'height': 0.8,
                        'title_font_size': 14,
                        'label_font_size': 12
                    },
                    'cmap': 'jet',
                    'opacity': 1.0,
                    'pickable': True
                }
            else:
                # 如果没有标量数据，显示为单色网格
                print("显示单色网格")
                default_kwargs = {
                    'show_edges': True,
                    'color': 'lightblue',
                    'opacity': 0.8,
                    'pickable': True
                }
            
            # 更新用户提供的参数
            default_kwargs.update(kwargs)
            
            # 添加网格
            actor = self.add_mesh(mesh, **default_kwargs)
            
            # 自动调整视图
            self.reset_camera()
            
            return actor
            
        except Exception as e:
            print(f"显示网格失败: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def set_background_color(self, color):
        """设置背景颜色"""
        if isinstance(color, tuple) and len(color) == 3:
            self.set_background(color)
        elif isinstance(color, str):
            color_map = {
                'white': (1, 1, 1),
                'black': (0, 0, 0),
                'gray': (0.5, 0.5, 0.5),
                'blue': (0.2, 0.2, 0.8)
            }
            if color.lower() in color_map:
                self.set_background(color_map[color.lower()])
    
    def take_screenshot(self, filename):
        """截图"""
        if self.plotter:
            try:
                self.plotter.screenshot(filename)
                return True
            except Exception as e:
                print(f"截图失败: {e}")
                return False
        return False
    
    def screenshot(self, filename=None):
        """截屏"""
        if filename:
            return self.take_screenshot(filename)
        else:
            # 返回图像数据
            if self.plotter:
                try:
                    return self.plotter.screenshot(transparent_background=False, return_img=True)
                except Exception as e:
                    print(f"获取截屏数据失败: {e}")
                    return None
            return None
    
    def export_scene(self, filename):
        """导出场景"""
        if self.plotter:
            try:
                # 导出为HTML格式
                if filename.endswith('.html'):
                    self.plotter.export_html(filename)
                # 导出为VTK格式
                elif filename.endswith('.vtk'):
                    if hasattr(self.plotter, 'export_vtk'):
                        self.plotter.export_vtk(filename)
                else:
                    print(f"不支持的导出格式: {filename}")
            except Exception as e:
                print(f"导出场景失败: {e}")
    
    def get_camera_position(self):
        """获取相机位置"""
        if self.plotter:
            try:
                return self.plotter.camera_position
            except Exception as e:
                print(f"获取相机位置失败: {e}")
                return None
    
    def enable_picking(self, callback=None):
        """启用拾取功能"""
        if self.plotter and PYVISTA_QT_AVAILABLE:
            try:
                if callback:
                    self.plotter.enable_mesh_picking(callback=callback)
                else:
                    self.plotter.enable_mesh_picking()
            except Exception as e:
                print(f"启用拾取功能失败: {e}")
    
    def disable_picking(self):
        """禁用拾取功能"""
        if self.plotter and PYVISTA_QT_AVAILABLE:
            try:
                self.plotter.disable_mesh_picking()
            except Exception as e:
                print(f"禁用拾取功能失败: {e}")
    
    def closeEvent(self, event):
        """关闭事件"""
        if self.plotter:
            try:
                self.plotter.close()
            except:
                pass
        super().closeEvent(event)
    
    def display_hotspot(self, main_mesh, hotspot_mesh, hotspot_centroid):
        """显示热点"""
        try:
            # 清除当前显示
            self.plotter.clear()
            
            # 显示主网格（半透明）
            self.plotter.add_mesh(
                main_mesh,
                scalars='Mises Stress',
                opacity=0.4,
                show_edges=False
            )
            
            # 显示热点（高亮）
            self.plotter.add_mesh(
                hotspot_mesh,
                scalars='Mises Stress',
                cmap='hot',
                show_edges=True,
                line_width=2
            )
            
            # 设置相机焦点到热点
            self.plotter.camera.focal_point = hotspot_centroid
            
            # 计算相机位置
            import numpy as np
            bounds = hotspot_mesh.bounds
            size = max(bounds[1]-bounds[0], bounds[3]-bounds[2], bounds[5]-bounds[4])
            camera_distance = size * 3
            self.plotter.camera.position = hotspot_centroid + np.array([0, 0, camera_distance])
            self.plotter.camera.view_up = [0, 1, 0]
            
            # 调整相机
            self.plotter.camera.tight(padding=0.1)
            
            # 添加标量条
            self.plotter.add_scalar_bar('Mises Stress', vertical=True)
            
            # 显示坐标轴
            self.plotter.show_axes()
            
        except Exception as e:
            print(f"显示热点时发生错误: {e}")
    
    def clear(self):
        """清除显示"""
        try:
            if hasattr(self, 'plotter') and self.plotter is not None:
                self.plotter.clear()
                self.current_actors = []
                if PYVISTA_QT_AVAILABLE:
                    self.plotter.render()
        except Exception as e:
            print(f"清除显示时发生错误: {e}")
    

class PyVistaViewerContainer(QWidget):
    """PyVista查看器容器组件，包含工具栏"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        self.setup_ui()
        self.setup_connections()
    
    def setup_ui(self):
        """设置UI"""
        layout = QVBoxLayout()
        
        # 创建3D视图
        self.viewer = PyVistaViewerWidget()
        layout.addWidget(self.viewer)
        
        self.setLayout(layout)
    
    def setup_connections(self):
        """设置信号连接"""
        pass
    
    def clear_plot(self):
        """清除绘图"""
        self.viewer.clear_plot()
    
    def clear(self):
        """清除显示 - 兼容性方法"""
        self.viewer.clear()
    
    def add_mesh(self, mesh, **kwargs):
        """添加网格"""
        return self.viewer.add_mesh(mesh, **kwargs)
    
    def add_mesh_with_scalars(self, mesh, scalars, scalar_name="Result", **kwargs):
        """添加带标量的网格"""
        return self.viewer.add_mesh_with_scalars(mesh, scalars, scalar_name, **kwargs)
    
    def screenshot(self, filename=None):
        """截屏"""
        return self.viewer.screenshot(filename)
    
    def reset_camera(self):
        """重置相机"""
        self.viewer.reset_camera()
    
    def display_mesh(self, mesh, **kwargs):
        """显示网格 - 新增方法"""
        return self.viewer.display_mesh(mesh, **kwargs)
    
    def set_background_color(self, color):
        """设置背景颜色 - 新增方法"""
        return self.viewer.set_background_color(color)
    
    def take_screenshot(self, filename):
        """截图 - 新增方法"""
        return self.viewer.take_screenshot(filename)


# 兼容性别名
PyVistaWidget = PyVistaViewerWidget
PyVistaViewerContainer = PyVistaViewerContainer
