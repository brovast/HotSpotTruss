#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import re
import os
import tempfile
import builtins
from typing import Optional


class DataFixer:
    """数据修复器，处理常见的数据格式问题"""
    
    @staticmethod
    def create_data_patch():
        """
        创建数据修复补丁，修复int()函数处理'0.'格式的问题
        """
        # 保存原始int函数
        original_int = builtins.int
        
        def patched_int(value, base=10):
            if isinstance(value, str) and base == 10:
                # 去除空格
                value = value.strip()
                
                # 处理 '0.' 格式
                if value.endswith('.') and value[:-1].isdigit():
                    value = value[:-1]
                
                # 处理浮点数格式
                if '.' in value:
                    try:
                        return original_int(float(value))
                    except ValueError:
                        pass
            
            return original_int(value, base)
        
        # 替换内置int函数
        builtins.int = patched_int
from typing import Optional


class DataFixer:
    """数据修复器，处理常见的数据格式问题"""
    
    @staticmethod
    def fix_number_format(text: str) -> str:
        """
        修复数字格式问题
        
        Args:
            text: 原始文本
            
        Returns:
            修复后的文本
        """
        # 修复 '0.' 这样的格式 -> '0'
        text = re.sub(r'\b(\d+)\.\s*(?=\s|$)', r'\1', text)
        
        # 修复科学计数法中的格式问题
        # 例如：1.E+00 -> 1.0E+00
        text = re.sub(r'(\d+)\.E([+-]\d+)', r'\1.0E\2', text)
        
        # 修复多余的空格
        text = re.sub(r'\s+', ' ', text)
        
        return text
    
    @staticmethod
    def create_data_patch():
        """
        创建数据修复补丁，修复int()函数的解析问题
        """
        # 保存原始int函数
        original_int = int
        
        def patched_int(value, base=10):
            """修复版本的int函数"""
            if isinstance(value, str):
                # 去除空格
                value = value.strip()
                
                # 处理 '0.' 格式
                if value.endswith('.'):
                    value = value[:-1]
                
                # 处理浮点数格式
                if '.' in value:
                    try:
                        return original_int(float(value))
                    except ValueError:
                        pass
                
                # 对于字符串，使用base参数
                return original_int(value, base)
            else:
                # 对于非字符串，不使用base参数
                return original_int(value)
        
        # 只在特定情况下替换int函数
        # 不要全局替换，因为这会影响Python内部机制
        return patched_int
    
    @staticmethod
    def safe_int(value, base=10):
        """
        安全的int转换函数，处理常见格式问题
        """
        if isinstance(value, str):
            # 去除空格
            value = value.strip()
            
            # 处理 '0.' 格式
            if value.endswith('.'):
                value = value[:-1]
            
            # 处理浮点数格式
            if '.' in value:
                try:
                    return int(float(value))
                except ValueError:
                    pass
            
            # 对于字符串，使用base参数
            return int(value, base)
        else:
            # 对于非字符串，不使用base参数
            return int(value)
    
    @staticmethod
    def fix_rst_file(file_path: str, output_path: Optional[str] = None) -> Optional[str]:
        """
        修复.rst文件中的数据格式问题
        
        Args:
            file_path: 原始文件路径
            output_path: 输出文件路径，如果为None则创建临时文件
            
        Returns:
            修复后的文件路径，失败返回None
        """
        try:
            # 检查文件是否存在
            if not os.path.exists(file_path):
                print(f"文件不存在: {file_path}")
                return None
            
            # 创建输出路径
            if output_path is None:
                # 创建临时文件
                temp_dir = tempfile.gettempdir()
                temp_name = f"fixed_{os.path.basename(file_path)}"
                output_path = os.path.join(temp_dir, temp_name)
            
            # 读取原始文件
            with open(file_path, 'rb') as f:
                content = f.read()
            
            # 尝试解码
            try:
                # 尝试UTF-8
                text_content = content.decode('utf-8')
            except UnicodeDecodeError:
                try:
                    # 尝试Latin-1
                    text_content = content.decode('latin-1')
                except UnicodeDecodeError:
                    # 尝试Windows-1252
                    text_content = content.decode('windows-1252', errors='ignore')
            
            # 应用修复
            fixed_content = DataFixer.fix_number_format(text_content)
            
            # 写入修复后的文件
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(fixed_content)
            
            print(f"文件修复完成: {output_path}")
            return output_path
            
        except Exception as e:
            print(f"修复文件时发生错误: {e}")
            return None


# 示例使用
if __name__ == "__main__":
    # 演示错误
    print("=== 演示错误 ===")
    try:
        result = int('0.')
        print(f"int('0.') = {result}")
    except ValueError as e:
        print(f"错误: {e}")
    
    # 应用修复补丁
    print("\n=== 应用修复补丁 ===")
    DataFixer.create_data_patch()
    
    # 测试修复后的效果
    print("修复后的测试:")
    test_cases = ['0', '0.', '123', '123.', '  42  ', '3.14']
    for test in test_cases:
        try:
            result = int(test)
            print(f"int('{test}') = {result}")
        except ValueError as e:
            print(f"int('{test}') 仍然失败: {e}")
