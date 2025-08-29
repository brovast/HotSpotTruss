import os
import datetime
from pathlib import Path
from PySide6 import QtWidgets, QtCore

# PPT处理模块导入
try:
    from pptx import Presentation
    from pptx.util import Inches, Cm
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    PPTX_AVAILABLE = True
except ImportError:
    print("Warning: python-pptx not available. PPT export functionality will be disabled.")
    PPTX_AVAILABLE = False


class HotspotPPTGenerator:
    """热点PPT生成器"""
    
    def __init__(self, parent_widget=None):
        self.parent_widget = parent_widget
        
    def check_dependencies(self):
        """检查PPT依赖是否可用"""
        return PPTX_AVAILABLE
    
    def create_ppt_presentation(self, screenshot_dir, component_name, threshold_value, threshold_type, update_callback=None):
        """创建PPT演示文稿，包含热点分析结果
        
        Args:
            screenshot_dir: 截图目录路径
            component_name: 组件名称
            threshold_value: 应力阈值
            threshold_type: 阈值类型 (absolute/percentage)
            update_callback: 进度更新回调函数
        
        Returns:
            str: PPT文件路径，失败返回None
        """
        if not PPTX_AVAILABLE:
            if self.parent_widget:
                QtWidgets.QMessageBox.warning(
                    self.parent_widget,
                    "缺少依赖",
                    "PPT功能需要安装python-pptx库\n请运行: pip install python-pptx"
                )
            return None

        try:
            # 检查截图目录
            if not os.path.exists(screenshot_dir):
                if self.parent_widget:
                    QtWidgets.QMessageBox.warning(
                        self.parent_widget,
                        "警告",
                        "没有找到截图目录\n请先执行循环截图操作"
                    )
                return None

            # 扫描截图目录，找到所有图片对
            screenshot_pairs = self.scan_screenshot_pairs(screenshot_dir)
            
            if not screenshot_pairs:
                if self.parent_widget:
                    QtWidgets.QMessageBox.warning(
                        self.parent_widget,
                        "警告", 
                        "截图目录中没有找到有效的热点图片对\n请确保已执行循环截图操作"
                    )
                return None

            # 创建PPT
            if update_callback:
                update_callback(f"正在创建PPT演示文稿，共 {len(screenshot_pairs)} 个热点...")
            
            ppt_path = self.generate_ppt(screenshot_pairs, screenshot_dir, component_name, 
                                       threshold_value, threshold_type, update_callback)
            
            return ppt_path

        except Exception as e:
            if self.parent_widget:
                QtWidgets.QMessageBox.critical(
                    self.parent_widget,
                    "错误",
                    f"创建PPT失败: {str(e)}"
                )
            if update_callback:
                update_callback(f"创建PPT失败: {str(e)}")
            return None

    def scan_screenshot_pairs(self, screenshot_dir):
        """扫描截图目录，找到整体图和局部图的配对"""
        try:
            screenshot_pairs = []
            
            # 获取所有PNG文件
            png_files = [f for f in os.listdir(screenshot_dir) if f.lower().endswith('.png')]
            
            # 按热点编号分组
            hotspot_groups = {}
            
            for filename in png_files:
                # 解析文件名：热点_001_节点_12345_应力_123.45_整体图.png
                if filename.startswith('热点_'):
                    parts = filename.split('_')
                    if len(parts) >= 6:
                        try:
                            hotspot_num = parts[1]  # 热点编号
                            node_id = parts[3]      # 节点ID
                            stress_value = parts[5] # 应力值
                            image_type = parts[6].split('.')[0]  # 整体图或局部图
                            
                            if hotspot_num not in hotspot_groups:
                                hotspot_groups[hotspot_num] = {
                                    'node_id': node_id,
                                    'stress_value': stress_value,
                                    'overall': None,
                                    'local': None
                                }
                            
                            if image_type == '整体图':
                                hotspot_groups[hotspot_num]['overall'] = filename
                            elif image_type == '局部图':
                                hotspot_groups[hotspot_num]['local'] = filename
                                
                        except (IndexError, ValueError):
                            continue
            
            # 只保留同时有整体图和局部图的热点
            for hotspot_num, group in hotspot_groups.items():
                if group['overall'] and group['local']:
                    screenshot_pairs.append({
                        'hotspot_num': hotspot_num,
                        'node_id': group['node_id'],
                        'stress_value': group['stress_value'],
                        'overall_image': os.path.join(screenshot_dir, group['overall']),
                        'local_image': os.path.join(screenshot_dir, group['local'])
                    })
            
            # 按热点编号排序
            screenshot_pairs.sort(key=lambda x: int(x['hotspot_num']))
            
            return screenshot_pairs
            
        except Exception as e:
            print(f"扫描截图文件失败: {e}")
            return []

    def generate_ppt(self, screenshot_pairs, output_dir, component_name, threshold_value, threshold_type, update_callback=None):
        """生成PPT演示文稿"""
        try:
            # 创建PPT演示文稿
            prs = Presentation()
            
            # 设置幻灯片尺寸（16:9）
            prs.slide_width = Inches(13.33)
            prs.slide_height = Inches(7.5)
            
            # 创建标题页
            self.add_title_slide(prs, component_name, threshold_value, threshold_type)
            
            # 为每个热点创建一页幻灯片
            for i, pair in enumerate(screenshot_pairs):
                if update_callback:
                    update_callback(f"正在处理热点 {i+1}/{len(screenshot_pairs)}: 节点{pair['node_id']}")
                self.add_hotspot_slide(prs, pair, i + 1)
            
            # 生成文件名和路径
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            
            # 清理组件名称用于文件名
            safe_component_name = component_name.replace("/", "_").replace("\\", "_").replace(":", "_")
            ppt_filename = f"{safe_component_name}_热点分析报告_{timestamp}.pptx"
            ppt_path = os.path.join(output_dir, ppt_filename)
            
            # 保存PPT
            prs.save(ppt_path)
            
            if update_callback:
                update_callback(f"PPT演示文稿已创建: {ppt_filename}")
            
            return ppt_path
            
        except Exception as e:
            print(f"生成PPT失败: {e}")
            raise e

    def add_title_slide(self, prs, component_name, threshold_value, threshold_type):
        """添加标题页"""
        try:
            # 使用标题布局
            slide_layout = prs.slide_layouts[0]  # 标题布局
            slide = prs.slides.add_slide(slide_layout)
            
            # 设置标题
            title = slide.shapes.title
            title.text = "远景能源-热点应力分析报告"
            
            # 设置副标题
            subtitle = slide.placeholders[1]
            
            threshold_type_text = "绝对值" if threshold_type == "absolute" else "百分比"
            current_time = datetime.datetime.now().strftime("%Y年%m月%d日 %H:%M")
            
            subtitle_text = f"""分析组件（component）: {component_name}
应力阈值: {threshold_value} ({threshold_type_text})
生成时间: {current_time}
分析软件: 桁架疲劳自动筛选热点并截图工具"""
            
            subtitle.text = subtitle_text
            
            # 设置字体样式
            title.text_frame.paragraphs[0].font.size = Inches(0.6)
            title.text_frame.paragraphs[0].font.bold = True
            title.text_frame.paragraphs[0].font.color.rgb = RGBColor(0, 51, 102)
            
            for paragraph in subtitle.text_frame.paragraphs:
                paragraph.font.size = Inches(0.25)
                paragraph.font.color.rgb = RGBColor(64, 64, 64)
                
        except Exception as e:
            print(f"添加标题页失败: {e}")

    def add_hotspot_slide(self, prs, pair, hotspot_index):
        """为每个热点添加幻灯片"""
        try:
            # 使用空白布局
            slide_layout = prs.slide_layouts[6]  # 空白布局
            slide = prs.slides.add_slide(slide_layout)
            
            # 添加标题文本框
            title_box = slide.shapes.add_textbox(
                Inches(0.5), Inches(0.2), Inches(12), Inches(0.8)
            )
            title_frame = title_box.text_frame
            title_frame.text = f"热点 {hotspot_index} - 节点 {pair['node_id']} (应力: {pair['stress_value']})"
            
            # 设置标题样式
            title_paragraph = title_frame.paragraphs[0]
            title_paragraph.font.size = Inches(0.4)
            title_paragraph.font.bold = True
            title_paragraph.font.color.rgb = RGBColor(0, 51, 102)
            title_paragraph.alignment = PP_ALIGN.CENTER
            
            # # 添加整体图（左侧，较大）
            # if os.path.exists(pair['overall_image']):
            #     overall_pic = slide.shapes.add_picture(
            #         pair['overall_image'],
            #         Inches(0.5),    # 左边距
            #         Inches(1.2),    # 上边距
            #         Inches(7.5),    # 宽度（较大）
            #         Inches(5.5)     # 高度
            #     )
            
            # # 添加局部图（右侧，较小）  
            # if os.path.exists(pair['local_image']):
            #     local_pic = slide.shapes.add_picture(
            #         pair['local_image'],
            #         Inches(8.5),    # 左边距（右侧位置）
            #         Inches(1.2),    # 上边距
            #         Inches(4.3),    # 宽度（较小）
            #         Inches(4.8)     # 高度
            #     )
            
            # 添加整体图（左侧）
            if os.path.exists(pair['overall_image']):
                overall_pic = slide.shapes.add_picture(
                    pair['overall_image'],
                    Inches(0.5),    # 左边距
                    Inches(1.2),    # 上边距
                    width=Inches(6.0)  # 只指定宽度，高度自动计算保持比例
                )
            
            # 添加局部图（右侧）  
            if os.path.exists(pair['local_image']):
                local_pic = slide.shapes.add_picture(
                    pair['local_image'],
                    Inches(7.0),    # 左边距（右侧位置，给整体图留出足够空间）
                    Inches(1.2),    # 上边距
                    width=Inches(6.0)  # 只指定宽度，保持与整体图相同的宽度
                )
            
            # 添加图片标签
            # 整体图标签
            overall_label = slide.shapes.add_textbox(
                Inches(0.5), Inches(6.8), Inches(7.5), Inches(0.4)
            )
            overall_label_frame = overall_label.text_frame
            overall_label_frame.text = "整体视图"
            overall_label_para = overall_label_frame.paragraphs[0]
            overall_label_para.font.size = Inches(0.2)
            overall_label_para.font.bold = True
            overall_label_para.alignment = PP_ALIGN.CENTER
            
            # 局部图标签
            local_label = slide.shapes.add_textbox(
                Inches(8.5), Inches(6.2), Inches(4.3), Inches(0.4)
            )
            local_label_frame = local_label.text_frame
            local_label_frame.text = "局部细节视图"
            local_label_para = local_label_frame.paragraphs[0]
            local_label_para.font.size = Inches(0.2)
            local_label_para.font.bold = True
            local_label_para.alignment = PP_ALIGN.CENTER
            
            # 添加分析信息文本框
            info_box = slide.shapes.add_textbox(
                Inches(8.5), Inches(6.6), Inches(4.3), Inches(0.6)
            )
            info_frame = info_box.text_frame
            info_text = f"""节点编号: {pair['node_id']}
应力值: {pair['stress_value']}
热点等级: {hotspot_index}"""
            info_frame.text = info_text
            
            for paragraph in info_frame.paragraphs:
                paragraph.font.size = Inches(0.15)
                paragraph.font.color.rgb = RGBColor(64, 64, 64)
                
        except Exception as e:
            print(f"添加热点幻灯片失败: {e}")

    @staticmethod
    def open_ppt_file(ppt_path, parent_widget=None):
        """打开PPT文件"""
        try:
            import subprocess
            import platform
            
            system = platform.system()
            if system == "Windows":
                os.startfile(ppt_path)
            elif system == "Darwin":  # macOS
                subprocess.run(["open", ppt_path])
            else:  # Linux
                subprocess.run(["xdg-open", ppt_path])
                
        except Exception as e:
            if parent_widget:
                QtWidgets.QMessageBox.warning(
                    parent_widget,
                    "警告",
                    f"无法自动打开PPT文件: {str(e)}\n请手动打开: {ppt_path}"
                )
            else:
                print(f"无法打开PPT文件: {e}")