import sys
import json
import os
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, 
                               QTextEdit, QFileDialog, QMessageBox, QGroupBox)
from PySide6.QtCore import Qt
import pandas as pd

class HotSpotTrussCalculator(QMainWindow):
    def __init__(self):
        super().__init__()
        self.config_file = "config.json"
        self.excel_data = {}
        self.init_ui()
        self.load_config()
    
    def init_ui(self):
        self.setWindowTitle("热点桁架疲劳计算器")
        self.setGeometry(100, 100, 900, 700)
        
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)
        
        # 文件选择区域
        file_group = QGroupBox("Excel文件选择")
        file_layout = QHBoxLayout(file_group)
        
        self.file_path_edit = QLineEdit()
        self.file_path_edit.setPlaceholderText("请选择Excel文件")
        file_layout.addWidget(self.file_path_edit)
        
        self.browse_button = QPushButton("浏览")
        self.browse_button.clicked.connect(self.browse_file)
        file_layout.addWidget(self.browse_button)
        
        self.load_excel_button = QPushButton("读取Excel数据")
        self.load_excel_button.clicked.connect(self.load_excel_data)
        file_layout.addWidget(self.load_excel_button)
        
        layout.addWidget(file_group)
        
        # Excel数据显示区域
        excel_group = QGroupBox("Excel数据")
        excel_layout = QVBoxLayout(excel_group)
        self.excel_data_text = QTextEdit()
        self.excel_data_text.setMaximumHeight(120)
        self.excel_data_text.setReadOnly(True)
        excel_layout.addWidget(self.excel_data_text)
        layout.addWidget(excel_group)
        
        # 参数输入区域
        param_group = QGroupBox("参数输入")
        param_layout = QVBoxLayout(param_group)
        
        # 位置输入
        position_layout = QHBoxLayout()
        position_layout.addWidget(QLabel("位置（多个用逗号分隔）:"))
        self.position_edit = QLineEdit()
        self.position_edit.setPlaceholderText("例如: 90, 100, 125")
        position_layout.addWidget(self.position_edit)
        param_layout.addLayout(position_layout)
        
        # 安全系数输入
        safety_layout = QHBoxLayout()
        safety_layout.addWidget(QLabel("安全系数:"))
        self.safety_factor_edit = QLineEdit()
        self.safety_factor_edit.setPlaceholderText("例如: 1.25")
        safety_layout.addWidget(self.safety_factor_edit)
        param_layout.addLayout(safety_layout)
        
        layout.addWidget(param_group)
        
        # 计算按钮
        self.calculate_button = QPushButton("计算")
        self.calculate_button.clicked.connect(self.calculate)
        layout.addWidget(self.calculate_button)
        
        # 结果显示区域
        result_group = QGroupBox("计算结果")
        result_layout = QVBoxLayout(result_group)
        
        self.result_text = QTextEdit()
        self.result_text.setReadOnly(True)
        result_layout.addWidget(self.result_text)
        
        layout.addWidget(result_group)
        
        # 保存配置按钮
        self.save_config_button = QPushButton("保存配置")
        self.save_config_button.clicked.connect(self.save_config)
        layout.addWidget(self.save_config_button)
    
    def browse_file(self):
        """浏览选择Excel文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择Excel文件", "", "Excel Files (*.xlsx *.xls)"
        )
        if file_path:
            self.file_path_edit.setText(file_path)
    
    def load_excel_data(self):
        """读取Excel文件中的指定单元格数据"""
        file_path = self.file_path_edit.text()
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
            data_text = f"""
读取的Excel数据：
Cycle Number: {self.excel_data['cycle_number']}
Acceleration x (m/s²): {self.excel_data['acceleration_x']}
Acceleration y (m/s²): {self.excel_data['acceleration_y']}
Angular acceleration x (rad/s²): {self.excel_data['angular_acceleration_x']}
Angular acceleration y (rad/s²): {self.excel_data['angular_acceleration_y']}
Angular acceleration z (rad/s²): {self.excel_data['angular_acceleration_z']}
            """
            self.excel_data_text.setText(data_text)
            
            QMessageBox.information(self, "成功", "Excel数据读取成功！")
            
        except Exception as e:
            QMessageBox.critical(self, "错误", f"读取Excel文件失败：{str(e)}")
    
    def calculate(self):
        """执行计算"""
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
            self.display_results(results)
            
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
    
    def display_results(self, results):
        """显示计算结果"""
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
        
        self.result_text.setText(result_text)
    
    def save_config(self):
        """保存配置到文件"""
        config = {
            'file_path': self.file_path_edit.text(),
            'positions': self.position_edit.text(),
            'safety_factor': self.safety_factor_edit.text(),
            'excel_data': self.excel_data,
            'last_results': self.result_text.toPlainText()
        }
        
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            QMessageBox.information(self, "成功", "配置保存成功！")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"保存配置失败：{str(e)}")
    
    def load_config(self):
        """从文件加载配置"""
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                
                self.file_path_edit.setText(config.get('file_path', ''))
                self.position_edit.setText(config.get('positions', ''))
                self.safety_factor_edit.setText(config.get('safety_factor', ''))
                self.excel_data = config.get('excel_data', {})
                
                # 如果有Excel数据，显示它
                if self.excel_data:
                    data_text = f"""
读取的Excel数据：
Cycle Number: {self.excel_data.get('cycle_number', 'N/A')}
Acceleration x (m/s²): {self.excel_data.get('acceleration_x', 'N/A')}
Acceleration y (m/s²): {self.excel_data.get('acceleration_y', 'N/A')}
Angular acceleration x (rad/s²): {self.excel_data.get('angular_acceleration_x', 'N/A')}
Angular acceleration y (rad/s²): {self.excel_data.get('angular_acceleration_y', 'N/A')}
Angular acceleration z (rad/s²): {self.excel_data.get('angular_acceleration_z', 'N/A')}
                    """
                    self.excel_data_text.setText(data_text)
                
                # 恢复上次的计算结果
                if config.get('last_results'):
                    self.result_text.setText(config.get('last_results'))
                
            except Exception as e:
                QMessageBox.warning(self, "警告", f"加载配置失败：{str(e)}")

def main():
    app = QApplication(sys.argv)
    calculator = HotSpotTrussCalculator()
    calculator.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
